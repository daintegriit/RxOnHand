from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.api.deps import get_current_user
from app.core.db import get_session
from app.models import Alert, User
from app.schemas import AlertOut

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertOut])
def list_alerts(
    include_acknowledged: bool = False,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    statement = select(Alert).order_by(Alert.severity, Alert.created_at.desc())
    if not include_acknowledged:
        statement = statement.where(Alert.acknowledged_at.is_(None))
    return session.exec(statement).all()


@router.post("/{alert_id}/acknowledge", response_model=AlertOut)
def acknowledge(alert_id: int, session: Session = Depends(get_session), _: User = Depends(get_current_user)):
    alert = session.get(Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="No alert with that id.")
    alert.acknowledged_at = datetime.now(UTC).replace(tzinfo=None)
    session.add(alert)
    session.commit()
    session.refresh(alert)
    return alert
