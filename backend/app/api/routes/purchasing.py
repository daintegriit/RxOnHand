"""Ordering routes. A suggestion is advice; an order is a commitment."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.api.deps import get_current_user, resolve_store
from app.core.db import get_session
from app.models import POStatus, PurchaseOrder, User, today
from app.schemas import OrderCreate, ReasonIn, ReceiveShipment
from app.services import purchasing

router = APIRouter(prefix="/api/purchasing", tags=["purchasing"])


def _load(session: Session, order_id: int) -> PurchaseOrder:
    order = session.get(PurchaseOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="No order with that id.")
    return order


def _guard(call):
    try:
        return call()
    except purchasing.PurchasingError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/suggestions")
def suggestions(
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    rows = purchasing.suggestions(session, store_id)
    return {
        "store_id": store_id,
        "as_of": today().isoformat(),
        "estimated_total": round(sum(r["estimated_cost"] for r in rows), 2),
        "suggestions": rows,
    }


@router.get("/orders")
def list_orders(
    open_only: bool = True,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    statement = select(PurchaseOrder).where(PurchaseOrder.store_id == store_id)
    if open_only:
        statement = statement.where(
            PurchaseOrder.status.in_([POStatus.DRAFT, POStatus.SUBMITTED, POStatus.PARTIAL])
        )
    orders = session.exec(statement.order_by(PurchaseOrder.created_at.desc())).all()
    return {"orders": [purchasing.order_view(session, order) for order in orders]}


@router.post("/orders", status_code=201)
def create_order(
    payload: OrderCreate,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    order = _guard(
        lambda: purchasing.create_order(
            session,
            store_id=payload.store_id or store_id,
            supplier_id=payload.supplier_id,
            lines=[line.model_dump() for line in payload.lines],
            note=payload.note,
            user_id=user.id,
        )
    )
    session.commit()
    return purchasing.order_view(session, order)


@router.get("/orders/{order_id}")
def get_order(
    order_id: int,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    return purchasing.order_view(session, _load(session, order_id))


@router.post("/orders/{order_id}/submit")
def submit(
    order_id: int,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    order = _guard(lambda: purchasing.submit(session, _load(session, order_id)))
    session.commit()
    return purchasing.order_view(session, order)


@router.post("/orders/{order_id}/receive")
def receive(
    order_id: int,
    payload: ReceiveShipment,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    """Books stock in and releases any fill that was waiting on it."""
    order = _load(session, order_id)
    result = _guard(
        lambda: purchasing.receive(
            session,
            order,
            [receipt.model_dump() for receipt in payload.receipts],
            user_id=user.id,
        )
    )
    session.commit()
    return result


@router.post("/orders/{order_id}/cancel")
def cancel(
    order_id: int,
    payload: ReasonIn | None = None,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    order = _guard(
        lambda: purchasing.cancel(
            session, _load(session, order_id), reason=payload.reason if payload else ""
        )
    )
    session.commit()
    return purchasing.order_view(session, order)


@router.post("/orders/{order_id}/close-short")
def close_short(
    order_id: int,
    payload: ReasonIn | None = None,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    order = _guard(
        lambda: purchasing.close_short(
            session, _load(session, order_id), reason=payload.reason if payload else ""
        )
    )
    session.commit()
    return purchasing.order_view(session, order)
