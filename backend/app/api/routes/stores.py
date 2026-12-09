from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.api.deps import get_current_user
from app.core.db import get_session
from app.models import Store, User

router = APIRouter(prefix="/api/stores", tags=["stores"])


@router.get("")
def list_stores(session: Session = Depends(get_session), _: User = Depends(get_current_user)):
    return session.exec(select(Store).where(Store.is_active == True).order_by(Store.name)).all()  # noqa: E712


@router.get("/{store_id}")
def get_store(store_id: int, session: Session = Depends(get_session), _: User = Depends(get_current_user)):
    store = session.get(Store, store_id)
    if not store:
        raise HTTPException(status_code=404, detail="No store with that id.")
    return store
