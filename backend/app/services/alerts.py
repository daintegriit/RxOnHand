"""Alert writing with de-duplication, so a nightly job doesn't spam the queue."""

import json
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.models import Alert, AlertKind, Severity


def upsert_alert(
    session: Session,
    *,
    kind: AlertKind,
    title: str,
    dedupe_key: str,
    severity: Severity = Severity.WARNING,
    detail: str = "",
    payload: dict | None = None,
    store_id: int | None = None,
    drug_id: int | None = None,
    batch_id: int | None = None,
    customer_id: int | None = None,
    source_module: str = "",
) -> Alert:
    existing = session.exec(
        select(Alert).where(Alert.dedupe_key == dedupe_key, Alert.acknowledged_at.is_(None))
    ).first()
    payload_json = json.dumps(payload or {}, default=str)

    if existing:
        existing.title = title
        existing.detail = detail
        existing.severity = severity
        existing.payload_json = payload_json
        existing.store_id = store_id
        existing.created_at = datetime.now(UTC).replace(tzinfo=None)
        session.add(existing)
        return existing

    alert = Alert(
        kind=kind,
        store_id=store_id,
        severity=severity,
        title=title,
        detail=detail,
        payload_json=payload_json,
        drug_id=drug_id,
        batch_id=batch_id,
        customer_id=customer_id,
        source_module=source_module,
        dedupe_key=dedupe_key,
    )
    session.add(alert)
    return alert
