"""Module 2 - expiry exposure, dispensing anomalies, recall matching.

Expiry is arithmetic against the demand forecast, not a guess: given FEFO
picking order, how many units of this lot can realistically be consumed before
it dies? Anything left over is projected waste, priced at lot cost.

The anomaly half is intentionally a statistical screen, not a classifier. It
raises questions for a pharmacist; it does not accuse anyone of anything.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlmodel import Session, select

from app.ai.base import AIModule, ModuleResult, ModuleStatus, register
from app.ai.forecasting import daily_demand
from app.core.config import settings
from app.models import AlertKind, Batch, DispenseEvent, Drug, Prescription, Severity
from app.services.alerts import upsert_alert

ANOMALY_Z = 2.5
CONTROLLED_ANOMALY_Z = 2.0


class ExpiryRiskModule(AIModule):
    key = "expiry_risk"
    name = "Expiry and waste exposure"
    description = (
        "Projects, lot by lot, how many units will expire unsold given current demand "
        "and FEFO picking order, and prices the resulting waste."
    )
    status = ModuleStatus.IMPLEMENTED
    requires = ["lot-level stock with expiry dates", "dispense history"]

    def run(self, session: Session, **kwargs: Any) -> ModuleResult:
        as_of: date = kwargs.get("as_of") or date.today()
        store_id: int | None = kwargs.get("store_id")
        window_days: int = int(kwargs.get("window_days") or settings.expiry_alert_days)
        emit_alerts: bool = bool(kwargs.get("emit_alerts", False))
        horizon_cap = as_of + timedelta(days=window_days)

        statement = (
            select(Batch)
            .where(Batch.quantity_on_hand > 0, Batch.expiry_date <= horizon_cap)
            .order_by(Batch.store_id, Batch.drug_id, Batch.expiry_date)
        )
        if store_id is not None:
            statement = statement.where(Batch.store_id == store_id)
        batches = session.exec(statement).all()

        # Keyed by (store, drug): a lot in Babylon is consumed by Babylon's counter.
        demand_cache: dict[tuple[int, int], float] = {}
        consumed_ahead: dict[tuple[int, int], int] = {}
        findings = []

        for batch in batches:
            key = (batch.store_id, batch.drug_id)
            if key not in demand_cache:
                series = daily_demand(session, batch.drug_id, store_id=batch.store_id, end=as_of)
                demand_cache[key] = float(series.tail(90).mean()) if len(series) else 0.0
            mean_daily = demand_cache[key]

            days_left = max((batch.expiry_date - as_of).days, 0)
            # Lots expiring sooner are picked first, so subtract what they'll absorb.
            already_claimed = consumed_ahead.get(key, 0)
            capacity = max(mean_daily * days_left - already_claimed, 0.0)
            consumable = min(batch.quantity_on_hand, int(capacity))
            consumed_ahead[key] = already_claimed + consumable
            projected_waste = batch.quantity_on_hand - consumable

            if projected_waste <= 0:
                continue

            waste_value = round(projected_waste * batch.unit_cost, 2)
            urgency = 1 - (days_left / window_days) if window_days else 1.0
            share = projected_waste / batch.quantity_on_hand
            risk_score = round(min(max(0.6 * share + 0.4 * urgency, 0.0), 1.0), 3)

            drug = session.get(Drug, batch.drug_id)
            finding = {
                "batch_id": batch.id,
                "store_id": batch.store_id,
                "lot_number": batch.lot_number,
                "drug_id": batch.drug_id,
                "drug_name": drug.name if drug else str(batch.drug_id),
                "expiry_date": batch.expiry_date.isoformat(),
                "days_to_expiry": days_left,
                "quantity_on_hand": batch.quantity_on_hand,
                "projected_consumable": consumable,
                "projected_waste_units": projected_waste,
                "projected_waste_value": waste_value,
                "mean_daily_demand": round(mean_daily, 2),
                "risk_score": risk_score,
            }
            findings.append(finding)

            if emit_alerts:
                severity = Severity.CRITICAL if days_left <= 30 else Severity.WARNING
                upsert_alert(
                    session,
                    kind=AlertKind.EXPIRY_RISK,
                    severity=severity,
                    title=f"{finding['drug_name']} lot {batch.lot_number}: {projected_waste} units likely to expire",
                    detail=(
                        f"{days_left} days to expiry, {batch.quantity_on_hand} on hand, "
                        f"demand runs about {mean_daily:.1f}/day. Estimated loss ${waste_value:.2f}."
                    ),
                    payload=finding,
                    drug_id=batch.drug_id,
                    batch_id=batch.id,
                    store_id=batch.store_id,
                    dedupe_key=f"expiry:{batch.id}",
                    source_module=self.key,
                )

        findings.sort(key=lambda f: f["projected_waste_value"], reverse=True)
        total = round(sum(f["projected_waste_value"] for f in findings), 2)

        return ModuleResult(
            module=self.key,
            generated_at=datetime.now(UTC).isoformat(),
            confidence="medium" if findings else "high",
            notes=[
                "Waste projection assumes demand holds at its 90-day average and no lot is "
                "returned to the supplier. Returnable stock should be netted out before reporting."
            ],
            data={
                "as_of": as_of.isoformat(),
                "store_id": store_id,
                "window_days": window_days,
                "lots_at_risk": len(findings),
                "total_projected_waste_value": total,
                "findings": findings,
            },
        )


class DispenseAnomalyModule(AIModule):
    key = "dispense_anomaly"
    name = "Dispensing anomaly screen"
    description = (
        "Flags drugs whose recent dispensing volume departs sharply from their own baseline, "
        "and refills that arrive earlier than the prescribed days supply allows."
    )
    status = ModuleStatus.IMPLEMENTED
    requires = ["90+ days of dispense history"]

    def run(self, session: Session, **kwargs: Any) -> ModuleResult:
        as_of: date = kwargs.get("as_of") or date.today()
        store_id: int | None = kwargs.get("store_id")
        emit_alerts: bool = bool(kwargs.get("emit_alerts", False))
        lookback = int(kwargs.get("lookback_days") or 90)

        drugs = session.exec(select(Drug).where(Drug.is_active == True)).all()  # noqa: E712
        volume_flags = []

        for drug in drugs:
            series = daily_demand(session, drug.id, store_id=store_id, end=as_of)
            if len(series) < lookback // 2:
                continue
            window = series.tail(lookback)
            recent = window.tail(7).sum()
            weekly = window.rolling(7).sum().dropna()
            if len(weekly) < 8:
                continue
            mu, sigma = float(weekly.mean()), float(weekly.std(ddof=1))
            if sigma <= 0:
                continue
            z = (float(recent) - mu) / sigma
            threshold = CONTROLLED_ANOMALY_Z if drug.controlled_schedule else ANOMALY_Z
            if abs(z) < threshold:
                continue

            flag = {
                "drug_id": drug.id,
                "drug_name": drug.name,
                "controlled_schedule": drug.controlled_schedule,
                "last_7_days_units": int(recent),
                "baseline_weekly_mean": round(mu, 1),
                "baseline_weekly_sd": round(sigma, 1),
                "z_score": round(z, 2),
                "direction": "spike" if z > 0 else "drop",
            }
            volume_flags.append(flag)

            if emit_alerts:
                upsert_alert(
                    session,
                    kind=AlertKind.DISPENSE_ANOMALY,
                    severity=Severity.CRITICAL if drug.controlled_schedule else Severity.WARNING,
                    title=f"{drug.name}: dispensing {flag['direction']} ({z:+.1f} SD from baseline)",
                    detail=(
                        f"{int(recent)} units in the last 7 days against a weekly average of {mu:.0f}. "
                        "Check for a data entry error, a bulk order, or a diversion pattern."
                    ),
                    payload=flag,
                    drug_id=drug.id,
                    store_id=store_id,
                    dedupe_key=f"anomaly:volume:{store_id}:{drug.id}:{as_of.isocalendar().week}",
                    source_module=self.key,
                )

        refills = self._early_refills(session, as_of, store_id=store_id)

        return ModuleResult(
            module=self.key,
            generated_at=datetime.now(UTC).isoformat(),
            confidence="medium",
            notes=[
                "This is a screen, not a determination. A flag means the number is unusual for "
                "this pharmacy's own history and a human should look at it.",
                "Z-scores assume roughly stable weekly volume; a new drug or a seasonal product "
                "will trip it legitimately.",
            ],
            data={
                "as_of": as_of.isoformat(),
                "volume_flags": sorted(volume_flags, key=lambda f: abs(f["z_score"]), reverse=True),
                "early_refills": refills["flags"],
                "early_refill_coverage": {
                    "intervals_evaluated": refills["intervals_evaluated"],
                    "intervals_skipped_no_prescription": refills["intervals_skipped_no_prescription"],
                },
            },
        )

    def _early_refills(
        self, session: Session, as_of: date, store_id: int | None = None, days_back: int = 60
    ) -> dict:
        """Same customer, same drug, refilled before the previous supply ran out.

        The expected interval comes from the prescription's days_supply. An
        earlier version used the dispensed quantity as a stand-in for days,
        which assumes one unit a day — wrong for anything taken twice daily,
        and wrong in the direction that generates flags. Against seeded data it
        produced six thousand of them, which is the same as producing none.

        A fill with no prescription attached is not evaluated at all. We do not
        know what interval it was supposed to cover, and inventing one is how
        the previous version got there. The count of skipped fills is returned
        so the number of flags can be read honestly.

        Deliberately not store-scoped: filling the same script at three
        branches in one week is exactly what a single-store view misses.
        """
        since = datetime.combine(as_of - timedelta(days=days_back), datetime.min.time())
        events = session.exec(
            select(DispenseEvent)
            .where(
                DispenseEvent.dispensed_at >= since,
                DispenseEvent.customer_id.is_not(None),
                DispenseEvent.voided_at.is_(None),
            )
            .order_by(DispenseEvent.customer_id, DispenseEvent.drug_id, DispenseEvent.dispensed_at)
        ).all()

        by_pair: dict[tuple[int, int], list[DispenseEvent]] = {}
        for event in events:
            by_pair.setdefault((event.customer_id, event.drug_id), []).append(event)

        prescriptions: dict[int, Prescription] = {}
        findings: list[dict] = []
        evaluated = 0
        skipped_no_prescription = 0

        for (customer_id, drug_id), fills in by_pair.items():
            for previous, current in zip(fills, fills[1:]):
                if previous.prescription_id is None:
                    skipped_no_prescription += 1
                    continue

                script = prescriptions.get(previous.prescription_id)
                if script is None:
                    script = session.get(Prescription, previous.prescription_id)
                    if script is None:
                        skipped_no_prescription += 1
                        continue
                    prescriptions[previous.prescription_id] = script

                expected_days = script.days_supply
                if not expected_days or expected_days <= 0:
                    skipped_no_prescription += 1
                    continue

                evaluated += 1
                gap = (current.dispensed_at - previous.dispensed_at).days
                # 75% of the supply is the common threshold: a few days early is
                # a refill run, not a pattern.
                if gap >= expected_days * 0.75:
                    continue

                drug = session.get(Drug, drug_id)
                findings.append(
                    {
                        "customer_id": customer_id,
                        "drug_id": drug_id,
                        "drug_name": drug.name if drug else str(drug_id),
                        "controlled_schedule": drug.controlled_schedule if drug else None,
                        "stores_involved": sorted({previous.store_id, current.store_id}),
                        "days_between_fills": gap,
                        "expected_days_supply": expected_days,
                        "days_early": expected_days - gap,
                        "last_fill": current.dispensed_at.date().isoformat(),
                    }
                )

        findings.sort(key=lambda f: (f["controlled_schedule"] is None, -f["days_early"]))
        return {
            "flags": findings,
            "intervals_evaluated": evaluated,
            "intervals_skipped_no_prescription": skipped_no_prescription,
        }


expiry_module = register(ExpiryRiskModule())
anomaly_module = register(DispenseAnomalyModule())
