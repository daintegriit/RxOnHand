"""Drugs and suppliers: the reference data everything else points at."""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, func, select

from app.api.deps import get_current_user, resolve_store
from app.core.db import get_session
from app.models import Batch, Drug, Supplier, User
from app.schemas import DrugIn, DrugStock
from app.services import inventory

router = APIRouter(prefix="/api", tags=["catalog"])


@router.get("/drugs", response_model=list[DrugStock])
def list_drugs(
    q: str | None = None,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    statement = select(Drug).where(Drug.is_active == True)  # noqa: E712
    if q:
        statement = statement.where(Drug.name.ilike(f"%{q}%"))
    drugs = session.exec(statement.order_by(Drug.name)).all()

    rows = []
    for drug in drugs:
        stats = session.exec(
            select(func.count(Batch.id), func.min(Batch.expiry_date)).where(
                Batch.drug_id == drug.id, Batch.store_id == store_id, Batch.quantity_on_hand > 0
            )
        ).first()
        lots, earliest = stats or (0, None)
        rows.append(
            DrugStock(
                id=drug.id,
                ndc_code=drug.ndc_code,
                name=drug.name,
                strength=drug.strength,
                form=drug.form,
                controlled_schedule=drug.controlled_schedule,
                on_hand=inventory.on_hand(session, drug.id, store_id),
                lots=int(lots or 0),
                earliest_expiry=earliest,
                unit_price=inventory.price_for(session, drug.id, store_id),
            )
        )
    return rows


@router.post("/drugs", status_code=201)
def create_drug(payload: DrugIn, session: Session = Depends(get_session), _: User = Depends(get_current_user)):
    if session.exec(select(Drug).where(Drug.ndc_code == payload.ndc_code)).first():
        raise HTTPException(status_code=409, detail="That NDC is already in the catalog.")
    drug = Drug(**payload.model_dump())
    session.add(drug)
    session.commit()
    session.refresh(drug)
    return drug


@router.get("/drugs/{drug_id}")
def get_drug(
    drug_id: int,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    drug = session.get(Drug, drug_id)
    if not drug:
        raise HTTPException(status_code=404, detail="No drug with that id.")
    batches = session.exec(
        select(Batch)
        .where(Batch.drug_id == drug_id, Batch.store_id == store_id, Batch.quantity_on_hand > 0)
        .order_by(Batch.expiry_date)
    ).all()
    return {
        "drug": drug,
        "store_id": store_id,
        "batches": batches,
        "on_hand": inventory.on_hand(session, drug_id, store_id),
        "on_hand_by_store": inventory.on_hand_by_store(session, drug_id),
        "unit_price": inventory.price_for(session, drug_id, store_id),
    }


@router.get("/suppliers")
def list_suppliers(session: Session = Depends(get_session), _: User = Depends(get_current_user)):
    return session.exec(select(Supplier).order_by(Supplier.name)).all()
