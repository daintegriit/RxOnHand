"""Generic surface over the module registry, plus the dashboard rollups.

Adding a module means writing a class in app/ai/, not editing this file.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.ai import MODULES, NotImplementedYet
from app.ai.recall import RecallFeedUnavailable
from app.ai.forecasting import daily_demand
from app.api.deps import get_current_user, resolve_store
from app.core.config import settings
from app.core.db import get_session
from app.models import AlertKind, Drug, Severity, User, today
from app.services import inventory, purchasing
from app.services.alerts import upsert_alert

router = APIRouter(prefix="/api/ai", tags=["intelligence"])


@router.get("/modules")
def list_modules(_: User = Depends(get_current_user)):
    """What the system can do today, and what it only pretends to do. Keep this honest."""
    return [module.meta() for module in MODULES.values()]


@router.post("/{module_key}/run")
def run_module(
    module_key: str,
    params: dict | None = None,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    module = MODULES.get(module_key)
    if module is None:
        raise HTTPException(status_code=404, detail=f"No module named {module_key}.")
    try:
        result = module.run(session, **(params or {}))
    except NotImplementedYet as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except RecallFeedUnavailable as exc:
        # The upstream feed is down, not us. 502 so a caller can tell the
        # difference between "no recalls" and "we could not check".
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.commit()
    return result


@router.get("/forecast/{drug_id}")
def forecast(
    drug_id: int,
    horizon_days: int | None = None,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    return MODULES["forecasting"].run(
        session, drug_id=drug_id, store_id=store_id, horizon_days=horizon_days
    )


@router.get("/runway")
def runway(
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    """Every active drug ordered by how soon this store runs out. The dashboard's spine."""
    today = today()
    rows = []
    for drug in session.exec(select(Drug).where(Drug.is_active == True)).all():  # noqa: E712
        series = daily_demand(session, drug.id, store_id=store_id, end=today)
        mean_daily = float(series.tail(90).mean()) if len(series) else 0.0
        stock = inventory.on_hand(session, drug.id, store_id)
        lead_time = drug.lead_time_days or settings.default_lead_time_days
        days_left = round(stock / mean_daily, 1) if mean_daily > 0 else None
        rows.append(
            {
                "drug_id": drug.id,
                "name": drug.name,
                "strength": drug.strength,
                "controlled_schedule": drug.controlled_schedule,
                "on_hand": stock,
                "mean_daily_demand": round(mean_daily, 2),
                "days_of_supply": days_left,
                "lead_time_days": lead_time,
                "order_by_days": None if days_left is None else round(days_left - lead_time, 1),
            }
        )
    rows.sort(key=lambda r: (r["days_of_supply"] is None, r["days_of_supply"]))
    return {"as_of": today.isoformat(), "store_id": store_id, "drugs": rows}


@router.post("/nightly")
def nightly(
    store_id: int | None = None,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    """One call that runs every implemented module and writes alerts. Cron target."""
    expiry = MODULES["expiry_risk"].run(session, store_id=store_id, emit_alerts=True)
    anomalies = MODULES["dispense_anomaly"].run(session, store_id=store_id, emit_alerts=True)
    transfers = MODULES["transfers"].run(session, emit_alerts=True)

    # Recalls need the network, which the other modules do not. A feed outage
    # must not take the rest of the nightly run down with it — the result says
    # plainly that recalls were not checked, rather than implying they were.
    recall_summary: dict[str, object]
    try:
        recalls = MODULES["recall_match"].run(session, emit_alerts=True)
        recall_summary = {
            "checked": recalls["data"]["records_checked"],
            "quarantined": recalls["data"]["batches_quarantined"],
            "needs_review": len(recalls["data"]["needs_review"]),
        }
    except RecallFeedUnavailable as exc:
        recall_summary = {"checked": None, "error": str(exc)}

    # Reorder recommendations become alerts too, so the loop that ends in a
    # purchase order starts somewhere a human actually looks.
    reorder = purchasing.suggestions(session, store_id) if store_id else []
    for row in reorder:
        upsert_alert(
            session,
            kind=AlertKind.REORDER_DUE,
            severity=Severity.WARNING if row["confidence"] == "high" else Severity.INFO,
            title=f"Order {row['recommended_units']} units of {row['drug_name']}",
            detail=(
                f"{row['on_hand']} on hand against a reorder point of {row['reorder_point']}. "
                f"{row['supplier_name']}, {row['lead_time_days']}-day lead, "
                f"about ${row['estimated_cost']:.2f}. Forecast confidence: {row['confidence']}."
            ),
            payload=row,
            store_id=store_id,
            drug_id=row["drug_id"],
            dedupe_key=f"reorder:{store_id}:{row['drug_id']}",
            source_module="purchasing",
        )

    session.commit()
    return {
        "expiry_lots_at_risk": expiry["data"]["lots_at_risk"],
        "projected_waste_value": expiry["data"]["total_projected_waste_value"],
        "volume_flags": len(anomalies["data"]["volume_flags"]),
        "early_refill_flags": len(anomalies["data"]["early_refills"]),
        "transfer_suggestions": len(transfers["data"]["suggestions"]),
        "reorder_suggestions": len(reorder),
        "recalls": recall_summary,
    }
