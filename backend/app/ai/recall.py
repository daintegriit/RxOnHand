"""Module 6 - recall matching against the openFDA enforcement feed.

The asymmetry here drives the whole design. Leaving recalled product sellable
can hurt someone; quarantining good product wastes a pharmacist's afternoon.
So matching is deliberately split by confidence:

  NDC matches AND an exact lot code matches   -> quarantine, critical alert
  NDC matches AND the record says "all lots"  -> quarantine, critical alert
  NDC matches, lot codes unparseable/none     -> alert for manual review,
                                                 stock is NOT touched

That third branch is the honest one. `code_info` is free text written by the
recalling firm and there is no format; a matcher that pretended to understand
every variant would quietly pull good stock. Flagging for a human is correct
when the data does not support a decision.

The feed is injected rather than imported so tests never touch the network.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

from sqlmodel import Session, select

from app.ai.base import AIModule, ModuleResult, ModuleStatus, register
from app.core.config import settings
from app.models import (
    AlertKind,
    Batch,
    DispenseEvent,
    Drug,
    Recall,
    Severity,
    today,
)
from app.services.alerts import upsert_alert
from app.services.ndc import (
    extract_lot_codes,
    mentions_all_lots,
    ndc_matches,
    normalize_lot,
)

DEFAULT_LOOKBACK_DAYS = 90
DEFAULT_FETCH_LIMIT = 100


class RecallSource(Protocol):
    def fetch(self, since: date, limit: int) -> list[dict]: ...


class OpenFDARecallSource:
    """Live feed. openFDA allows modest anonymous use; no key needed."""

    def __init__(self, base_url: str | None = None, timeout: float = 20.0):
        self.base_url = (base_url or settings.openfda_base_url).rstrip("/")
        self.timeout = timeout

    def fetch(self, since: date, limit: int = DEFAULT_FETCH_LIMIT) -> list[dict]:
        import httpx

        until = today() + timedelta(days=1)
        # Plain spaces, not "+TO+". openFDA's docs write the range with plus
        # signs because a plus IS the URL encoding of a space — passing one
        # through a params dict encodes it again as %2B, which arrives as a
        # literal plus inside the range and makes the API return 500.
        params = {
            "search": f"report_date:[{since:%Y%m%d} TO {until:%Y%m%d}]",
            "limit": str(min(limit, 1000)),
        }
        url = f"{self.base_url}/drug/enforcement.json"
        try:
            response = httpx.get(url, params=params, timeout=self.timeout)
        except Exception as exc:  # noqa: BLE001 - network shape varies, answer is the same
            raise RecallFeedUnavailable(f"Could not reach {url}: {exc}") from exc

        # openFDA answers 404 for "nothing matched", which is not an error.
        if response.status_code == 404:
            return []
        if response.status_code == 429:
            raise RecallFeedUnavailable(
                f"{url} rate-limited this caller. openFDA allows a limited number "
                "of anonymous requests per day; add an API key to raise it."
            )
        if response.status_code != 200:
            # Say what happened, not what it probably was. Blaming rate limits
            # for a 5xx sends whoever reads this looking for an API key they
            # do not need.
            raise RecallFeedUnavailable(
                f"{url} returned HTTP {response.status_code}. "
                f"Response began: {response.text[:200]!r}"
            )
        return response.json().get("results", [])


class StaticRecallSource:
    """Fixed records, for tests and for replaying a saved feed."""

    def __init__(self, records: list[dict]):
        self._records = records

    def fetch(self, since: date, limit: int = DEFAULT_FETCH_LIMIT) -> list[dict]:
        return self._records[:limit]


class RecallFeedUnavailable(RuntimeError):
    """The feed could not be read. Distinct from 'no recalls matched'."""


def _ndcs_from(record: dict) -> list[str]:
    openfda = record.get("openfda") or {}
    ndcs = list(openfda.get("product_ndc") or [])
    if not ndcs and record.get("product_ndc"):
        ndcs = [record["product_ndc"]]
    return [n for n in ndcs if n]


def _severity_for(classification: str) -> Severity:
    """Class I is 'reasonable probability of serious harm or death'. Class II
    is temporary or reversible harm; Class III is unlikely to cause harm."""
    normalized = (classification or "").strip().upper()
    return Severity.CRITICAL if normalized in ("CLASS I", "I") else Severity.WARNING


def _upsert_recall(session: Session, record: dict) -> Recall:
    number = record.get("recall_number") or ""
    existing = session.exec(select(Recall).where(Recall.recall_number == number)).first()

    report_date = None
    raw_date = record.get("report_date")
    if raw_date and len(str(raw_date)) == 8:
        try:
            report_date = datetime.strptime(str(raw_date), "%Y%m%d").date()
        except ValueError:
            report_date = None

    fields = {
        "classification": record.get("classification", "") or "",
        "status": record.get("status", "") or "",
        "recalling_firm": record.get("recalling_firm", "") or "",
        "product_description": (record.get("product_description") or "")[:2000],
        "reason_for_recall": (record.get("reason_for_recall") or "")[:2000],
        "code_info": (record.get("code_info") or "")[:4000],
        "product_ndcs": ",".join(_ndcs_from(record)),
        "all_lots": mentions_all_lots(record.get("code_info") or ""),
        "report_date": report_date,
        "last_checked_at": datetime.now(UTC).replace(tzinfo=None),
    }

    if existing:
        for key, value in fields.items():
            setattr(existing, key, value)
        session.add(existing)
        return existing

    recall = Recall(recall_number=number, **fields)
    session.add(recall)
    session.flush()
    return recall


class RecallMatchModule(AIModule):
    key = "recall_match"
    name = "Recall matching"
    description = (
        "Matches openFDA enforcement records against lots on the shelf. Quarantines "
        "confident matches; flags the rest for a pharmacist rather than guessing."
    )
    status = ModuleStatus.IMPLEMENTED
    requires = ["outbound access to api.fda.gov", "NDC codes on every drug record"]

    def run(self, session: Session, **kwargs: Any) -> ModuleResult:
        source: RecallSource = kwargs.get("source") or OpenFDARecallSource()
        lookback = int(kwargs.get("lookback_days") or DEFAULT_LOOKBACK_DAYS)
        limit = int(kwargs.get("limit") or DEFAULT_FETCH_LIMIT)
        emit_alerts: bool = bool(kwargs.get("emit_alerts", True))
        # Quarantining is the safe direction for a confident match, so it is
        # the default. Pass apply=False to see what would happen first.
        apply: bool = bool(kwargs.get("apply", True))
        since: date = kwargs.get("since") or today() - timedelta(days=lookback)

        records = source.fetch(since, limit)

        drugs = session.exec(select(Drug)).all()
        quarantined: list[dict] = []
        needs_review: list[dict] = []
        checked = 0

        for record in records:
            checked += 1
            recall = _upsert_recall(session, record)
            recall_ndcs = _ndcs_from(record)
            if not recall_ndcs:
                continue

            affected_drugs = [
                d for d in drugs
                if any(ndc_matches(d.ndc_code, their) for their in recall_ndcs)
            ]
            if not affected_drugs:
                continue

            lot_codes = extract_lot_codes(record.get("code_info") or "")
            covers_all = recall.all_lots
            severity = _severity_for(recall.classification)

            for drug in affected_drugs:
                batches = session.exec(
                    select(Batch).where(
                        Batch.drug_id == drug.id,
                        Batch.quantity_on_hand > 0,
                        Batch.quarantined == False,  # noqa: E712
                    )
                ).all()
                if not batches:
                    continue

                confident = [
                    b for b in batches
                    if covers_all or normalize_lot(b.lot_number) in lot_codes
                ]

                if confident:
                    for batch in confident:
                        entry = {
                            "batch_id": batch.id,
                            "store_id": batch.store_id,
                            "drug_id": drug.id,
                            "drug_name": drug.name,
                            "lot_number": batch.lot_number,
                            "units": batch.quantity_on_hand,
                            "recall_number": recall.recall_number,
                            "classification": recall.classification,
                            "matched_on": "all lots" if covers_all else "lot code",
                            "customers_affected": self._customers_for(session, batch.id),
                        }
                        if apply:
                            batch.quarantined = True
                            batch.quarantined_at = datetime.now(UTC).replace(tzinfo=None)
                            batch.quarantine_reason = (
                                f"Recall {recall.recall_number} ({recall.classification})"
                            )
                            session.add(batch)
                        quarantined.append(entry)

                        if emit_alerts:
                            people = len(entry["customers_affected"])
                            upsert_alert(
                                session,
                                kind=AlertKind.RECALL,
                                severity=severity,
                                title=(
                                    f"{recall.classification or 'Recall'}: {drug.name} "
                                    f"lot {batch.lot_number} quarantined"
                                ),
                                detail=(
                                    f"{recall.reason_for_recall[:300]} "
                                    f"({batch.quantity_on_hand} units pulled"
                                    + (f"; {people} customers already received this lot)" if people else ")")
                                ),
                                payload=entry,
                                drug_id=drug.id,
                                batch_id=batch.id,
                                store_id=batch.store_id,
                                dedupe_key=f"recall:{recall.recall_number}:{batch.id}",
                                source_module=self.key,
                            )
                else:
                    # The product matches but the lot codes don't resolve. Do
                    # not touch stock — ask someone to read the notice.
                    entry = {
                        "drug_id": drug.id,
                        "drug_name": drug.name,
                        "recall_number": recall.recall_number,
                        "classification": recall.classification,
                        "code_info": recall.code_info[:300],
                        "lots_on_hand": [b.lot_number for b in batches],
                        "lot_codes_parsed": sorted(lot_codes),
                        "reason": (
                            "No lot codes could be read from the notice."
                            if not lot_codes
                            else "The notice names lots, none of which are on our shelves."
                        ),
                    }
                    needs_review.append(entry)

                    if emit_alerts and not lot_codes:
                        upsert_alert(
                            session,
                            kind=AlertKind.RECALL,
                            severity=severity,
                            title=f"Check by hand: {drug.name} may be in recall {recall.recall_number}",
                            detail=(
                                "The product matches but no lot codes could be read from the "
                                f"notice. Lots on hand: {', '.join(e for e in entry['lots_on_hand'][:10])}. "
                                f"Notice says: {recall.code_info[:200]}"
                            ),
                            payload=entry,
                            drug_id=drug.id,
                            dedupe_key=f"recall-review:{recall.recall_number}:{drug.id}",
                            source_module=self.key,
                        )

        notes = [
            "Lot codes come from a free-text field with no format. A product match "
            "with unreadable lot codes is reported for manual review rather than "
            "quarantined, because pulling good stock on a guess has its own cost.",
        ]
        if not apply and quarantined:
            notes.append("Dry run: nothing was quarantined. Re-run with apply=true to act.")
        if needs_review:
            notes.append(
                f"{len(needs_review)} product match(es) need a human to read the notice."
            )

        return ModuleResult(
            module=self.key,
            generated_at=datetime.now(UTC).isoformat(),
            confidence="high" if not needs_review else "medium",
            notes=notes,
            data={
                "since": since.isoformat(),
                "records_checked": checked,
                "applied": apply,
                "batches_quarantined": len(quarantined),
                "units_quarantined": sum(q["units"] for q in quarantined),
                "quarantined": quarantined,
                "needs_review": needs_review,
            },
        )

    def _customers_for(self, session: Session, batch_id: int) -> list[dict]:
        """Who already received stock from this lot.

        A recall is not only about what is on the shelf. Returns ids and dates
        rather than names: the caller is already authenticated, but there is no
        reason for a module result to carry names it does not need.
        """
        events = session.exec(
            select(DispenseEvent).where(
                DispenseEvent.batch_id == batch_id,
                DispenseEvent.customer_id.is_not(None),
                DispenseEvent.voided_at.is_(None),
            )
        ).all()
        seen: dict[int, dict] = {}
        for event in events:
            row = seen.setdefault(
                event.customer_id, {"customer_id": event.customer_id, "units": 0, "last_fill": None}
            )
            row["units"] += event.quantity
            stamp = event.dispensed_at.date().isoformat()
            if row["last_fill"] is None or stamp > row["last_fill"]:
                row["last_fill"] = stamp
        return sorted(seen.values(), key=lambda r: r["customer_id"])


recall_module = register(RecallMatchModule())
