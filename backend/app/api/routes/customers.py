"""Customer records and prescriptions. Every read here is PHI access and is audited."""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.api.deps import get_current_user, record_access, require_pharmacist
from app.core.db import get_session
from app.models import Customer, DispenseEvent, Drug, Prescription, User
from app.schemas import CustomerIn, CustomerOut, PrescriptionIn

router = APIRouter(prefix="/api", tags=["customers"])


@router.get("/customers", response_model=list[CustomerOut])
def list_customers(
    q: str | None = None,
    limit: int = 50,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    statement = select(Customer).order_by(Customer.last_name).limit(limit)
    if q:
        statement = statement.where(Customer.last_name.ilike(f"%{q}%"))
    customers = session.exec(statement).all()
    record_access(session, user, "list", "customer", q or "all")
    session.commit()
    return customers


@router.post("/customers", response_model=CustomerOut, status_code=201)
def create_customer(
    payload: CustomerIn, session: Session = Depends(get_session), user: User = Depends(require_pharmacist)
):
    customer = Customer(**payload.model_dump())
    session.add(customer)
    session.commit()
    session.refresh(customer)
    record_access(session, user, "create", "customer", customer.id)
    session.commit()
    return customer


@router.get("/customers/{customer_id}")
def get_customer(
    customer_id: int, session: Session = Depends(get_session), user: User = Depends(require_pharmacist)
):
    customer = session.get(Customer, customer_id)
    if not customer:
        raise HTTPException(status_code=404, detail="No customer with that id.")

    prescriptions = session.exec(
        select(Prescription).where(Prescription.customer_id == customer_id)
    ).all()
    fills = session.exec(
        select(DispenseEvent)
        .where(DispenseEvent.customer_id == customer_id)
        .order_by(DispenseEvent.dispensed_at.desc())
        .limit(50)
    ).all()
    drug_names = {d.id: d.name for d in session.exec(select(Drug)).all()}

    record_access(session, user, "read", "customer", customer_id)
    session.commit()
    return {
        "customer": customer,
        "prescriptions": [
            {**p.model_dump(), "drug_name": drug_names.get(p.drug_id)} for p in prescriptions
        ],
        "recent_fills": [
            {**f.model_dump(), "drug_name": drug_names.get(f.drug_id)} for f in fills
        ],
    }


@router.post("/prescriptions", status_code=201)
def create_prescription(
    payload: PrescriptionIn, session: Session = Depends(get_session), user: User = Depends(require_pharmacist)
):
    prescription = Prescription(**payload.model_dump())
    session.add(prescription)
    session.commit()
    session.refresh(prescription)
    record_access(session, user, "create", "prescription", prescription.id)
    session.commit()
    return prescription
