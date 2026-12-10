"""Module 5 - inter-store transfer suggestions.

Falls out of the other two modules almost for free, and it is the reason
multi-store inventory is worth modelling properly: when one branch is about to
run out and another is sitting on stock it will not sell before expiry, moving
units beats both a rush order and a write-off.

Only suggests a move when it is defensible on both ends: the receiving store is
genuinely short, and the sending store still clears its own reorder point after
giving the units up.
"""

from datetime import UTC, date, datetime
from typing import Any

from sqlmodel import Session, select

from app.ai.base import AIModule, ModuleResult, ModuleStatus, register
from app.ai.forecasting import daily_demand
from app.core.config import settings
from app.models import AlertKind, Drug, Severity, Store, today
from app.services import inventory
from app.services.alerts import upsert_alert
from app.services.geo import haversine_miles

MAX_TRANSFER_MILES = 25.0


class TransferSuggestionModule(AIModule):
    key = "transfers"
    name = "Inter-store transfer suggestions"
    description = (
        "Pairs a store about to stock out with a nearby store holding surplus it won't sell "
        "in time, and sizes the move so neither store ends up short."
    )
    status = ModuleStatus.IMPLEMENTED
    requires = ["store coordinates", "per-store dispense history"]

    def run(self, session: Session, **kwargs: Any) -> ModuleResult:
        as_of: date = kwargs.get("as_of") or today()
        emit_alerts: bool = bool(kwargs.get("emit_alerts", False))
        max_miles: float = float(kwargs.get("max_miles") or MAX_TRANSFER_MILES)

        stores = session.exec(select(Store).where(Store.is_active == True)).all()  # noqa: E712
        drugs = session.exec(select(Drug).where(Drug.is_active == True)).all()  # noqa: E712
        by_id = {s.id: s for s in stores}

        suggestions = []
        for drug in drugs:
            stock = inventory.on_hand_by_store(session, drug.id, as_of=as_of)
            if len(stock) < 1:
                continue

            lead_time_days = drug.lead_time_days or settings.default_lead_time_days
            profile = {}
            for store in stores:
                series = daily_demand(session, drug.id, store_id=store.id, end=as_of)
                mean_daily = float(series.tail(90).mean()) if len(series) else 0.0
                units = stock.get(store.id, 0)
                profile[store.id] = {
                    "units": units,
                    "mean_daily": mean_daily,
                    "days_of_supply": (units / mean_daily) if mean_daily > 0 else None,
                    "reorder_point": mean_daily * lead_time_days,
                }

            # Short = will run dry before a wholesaler order could land.
            short = [
                (sid, p)
                for sid, p in profile.items()
                if p["days_of_supply"] is not None and p["days_of_supply"] < lead_time_days
            ]
            for sid, need in short:
                deficit = int(round(need["reorder_point"] * 1.5 - need["units"]))
                if deficit <= 0:
                    continue

                candidates = []
                for other_id, have in profile.items():
                    if other_id == sid or have["units"] <= 0:
                        continue
                    spare = int(have["units"] - have["reorder_point"] * 1.5)
                    if spare <= 0:
                        continue
                    distance = haversine_miles(
                        by_id[sid].latitude, by_id[sid].longitude,
                        by_id[other_id].latitude, by_id[other_id].longitude,
                    )
                    if distance > max_miles:
                        continue
                    candidates.append((distance, other_id, spare))

                if not candidates:
                    continue
                candidates.sort()
                distance, source_id, spare = candidates[0]
                move = min(deficit, spare)

                suggestion = {
                    "drug_id": drug.id,
                    "drug_name": drug.name,
                    "from_store_id": source_id,
                    "from_store": by_id[source_id].name,
                    "to_store_id": sid,
                    "to_store": by_id[sid].name,
                    "units": move,
                    "distance_miles": round(distance, 1),
                    "receiving_days_of_supply": round(need["days_of_supply"], 1),
                    "sending_units_after": profile[source_id]["units"] - move,
                }
                suggestions.append(suggestion)

                if emit_alerts:
                    upsert_alert(
                        session,
                        kind=AlertKind.TRANSFER_SUGGESTION,
                        severity=Severity.INFO,
                        title=f"Move {move} units of {drug.name} from {by_id[source_id].name}",
                        detail=(
                            f"{by_id[sid].name} has about {need['days_of_supply']:.1f} days left; "
                            f"{by_id[source_id].name} is {distance:.1f} miles away with spare stock."
                        ),
                        payload=suggestion,
                        drug_id=drug.id,
                        store_id=sid,
                        dedupe_key=f"transfer:{drug.id}:{source_id}:{sid}",
                        source_module=self.key,
                    )

        return ModuleResult(
            module=self.key,
            generated_at=datetime.now(UTC).isoformat(),
            confidence="medium",
            notes=[
                "Transfer economics are not modelled. A courier run costs money; below roughly "
                "a case, ordering from the wholesaler is usually cheaper. Add the cost comparison "
                "before turning these into automatic transfers.",
                "Controlled substances are included in the arithmetic but transfers of them carry "
                "DEA recordkeeping requirements this system does not generate.",
            ],
            data={"as_of": as_of.isoformat(), "suggestions": suggestions},
        )


transfer_module = register(TransferSuggestionModule())
