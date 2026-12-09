"""Receiving, dispensing, and the ledger. All scoped to one counter."""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.api.deps import get_current_user, record_access, resolve_store
from app.core.db import get_session
from app.models import Batch, InventoryTxn, User
from app.schemas import DispenseIn, DispenseOut, ReceiveIn
from app.services import inventory

router = APIRouter(prefix="/api/stock", tags=["stock"])


@router.post("/receive", status_code=201)
def receive(
    payload: ReceiveIn,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    batch = inventory.receive_stock(
        session,
        store_id=payload.store_id or store_id,
        drug_id=payload.drug_id,
        lot_number=payload.lot_number,
        quantity=payload.quantity,
        expiry_date=payload.expiry_date,
        unit_cost=payload.unit_cost,
        user_id=user.id,
    )
    session.commit()
    session.refresh(batch)
    return batch


@router.post("/dispense", response_model=DispenseOut)
def dispense(
    payload: DispenseIn,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    target_store = payload.store_id or store_id
    try:
        events = inventory.dispense(
            session,
            store_id=target_store,
            drug_id=payload.drug_id,
            quantity=payload.quantity,
            customer_id=payload.customer_id,
            prescription_id=payload.prescription_id,
            user_id=user.id,
        )
    except inventory.InsufficientStock as exc:
        raise HTTPException(
            status_code=409,
            detail=f"Only {exc.available} units on hand here; {exc.requested} were requested.",
        ) from exc

    if payload.customer_id:
        record_access(session, user, "dispense", "customer", payload.customer_id)
    session.commit()

    lots = []
    for event in events:
        batch = session.get(Batch, event.batch_id)
        lots.append({"batch_id": batch.id, "lot_number": batch.lot_number, "units": event.quantity})
    return DispenseOut(
        dispense_ids=[e.id for e in events],
        lots_used=lots,
        remaining_on_hand=inventory.on_hand(session, payload.drug_id, target_store),
    )


@router.post("/write-off-expired")
def write_off(
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    written = inventory.write_off_expired(session, store_id=store_id)
    session.commit()
    return {"lots_written_off": len(written), "detail": written}


@router.get("/ledger")
def ledger(
    drug_id: int | None = None,
    limit: int = 100,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    statement = (
        select(InventoryTxn)
        .where(InventoryTxn.store_id == store_id)
        .order_by(InventoryTxn.created_at.desc())
        .limit(limit)
    )
    if drug_id:
        statement = statement.where(InventoryTxn.drug_id == drug_id)
    return session.exec(statement).all()
