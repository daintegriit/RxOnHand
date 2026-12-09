"""The counter's work queue. Every route here touches PHI, so every route audits."""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.ai import MODULES
from app.api.deps import get_current_user, record_access, require_pharmacist, resolve_store
from app.core.db import get_session
from app.models import Customer, DispenseEvent, Fill, FillStatus, User
from app.schemas import FillCreate, FillOut, HoldIn, PullIn, RejectIn
from app.services import fills as workflow

router = APIRouter(prefix="/api/fills", tags=["fills"])


def _load(session: Session, fill_id: int) -> Fill:
    fill = session.get(Fill, fill_id)
    if fill is None:
        raise HTTPException(status_code=404, detail="No fill with that id.")
    return fill


def _guard(call):
    """Workflow refusals are the user doing something out of order, not a server fault."""
    try:
        return call()
    except workflow.FillError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/queue")
def queue(
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    rows = workflow.queue_view(session, store_id)
    record_access(session, user, "list", "fill_queue", store_id)
    session.commit()
    return {"store_id": store_id, "fills": rows}


@router.post("", response_model=FillOut, status_code=201)
def create(
    payload: FillCreate,
    store_id: int = Depends(resolve_store),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    if session.get(Customer, payload.customer_id) is None:
        raise HTTPException(status_code=404, detail="No customer with that id.")

    fill = _guard(
        lambda: workflow.create_fill(
            session,
            store_id=payload.store_id or store_id,
            customer_id=payload.customer_id,
            drug_id=payload.drug_id,
            prescription_id=payload.prescription_id,
            quantity=payload.quantity,
            note=payload.note,
            user_id=user.id,
        )
    )
    record_access(session, user, "create", "fill", fill.id)
    session.commit()
    session.refresh(fill)
    return fill


@router.get("/{fill_id}")
def detail(
    fill_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    fill = _load(session, fill_id)
    events = session.exec(
        select(DispenseEvent).where(DispenseEvent.fill_id == fill_id)
    ).all()
    record_access(session, user, "read", "fill", fill_id)
    session.commit()
    return {
        "fill": fill,
        "owed": fill.quantity_requested - fill.quantity_dispensed,
        "lots_used": [
            {"batch_id": e.batch_id, "units": e.quantity, "voided": e.voided_at is not None}
            for e in events
        ],
    }


@router.get("/{fill_id}/clinical")
def clinical(
    fill_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    """Allergy, adherence and duplicate-therapy checks for this fill.

    Read at the point of verification, which is the only moment the answer can
    still change what happens. It does NOT check drug-drug interactions, and
    says so in its own result rather than leaving that to be assumed.
    """
    fill = _load(session, fill_id)
    result = MODULES["clinical_checks"].run(
        session, customer_id=fill.customer_id, drug_id=fill.drug_id
    )
    record_access(session, user, "clinical_check", "fill", fill_id)
    session.commit()
    return result


@router.post("/{fill_id}/pull")
def pull(
    fill_id: int,
    payload: PullIn | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    """Technician or pharmacist takes the units off the shelf."""
    fill = _load(session, fill_id)
    result = _guard(
        lambda: workflow.pull_stock(
            session,
            fill,
            user_id=user.id,
            allow_partial=payload.allow_partial if payload else True,
        )
    )
    session.commit()
    return result


@router.post("/{fill_id}/verify", response_model=FillOut)
def verify(
    fill_id: int,
    allow_self_check: bool = False,
    session: Session = Depends(get_session),
    pharmacist: User = Depends(require_pharmacist),
):
    """Pharmacist sign-off. Refuses self-checks unless one is explicitly recorded."""
    fill = _load(session, fill_id)
    verified = _guard(
        lambda: workflow.verify(
            session, fill, pharmacist=pharmacist, allow_self_check=allow_self_check
        )
    )
    record_access(session, pharmacist, "verify", "fill", fill_id)
    session.commit()
    session.refresh(verified)
    return verified


@router.post("/{fill_id}/reject", response_model=FillOut)
def reject(
    fill_id: int,
    payload: RejectIn,
    session: Session = Depends(get_session),
    pharmacist: User = Depends(require_pharmacist),
):
    fill = _load(session, fill_id)
    rejected = _guard(lambda: workflow.reject(session, fill, reason=payload.reason))
    session.commit()
    session.refresh(rejected)
    return rejected


@router.post("/{fill_id}/pickup", response_model=FillOut)
def pickup(
    fill_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    fill = _load(session, fill_id)
    done = _guard(lambda: workflow.hand_over(session, fill))
    record_access(session, user, "pickup", "fill", fill_id)
    session.commit()
    session.refresh(done)
    return done


@router.post("/{fill_id}/hold", response_model=FillOut)
def hold(
    fill_id: int,
    payload: HoldIn,
    session: Session = Depends(get_session),
    _: User = Depends(get_current_user),
):
    fill = _load(session, fill_id)
    if fill.status not in (FillStatus.QUEUED, FillStatus.IN_PROGRESS, FillStatus.AWAITING_VERIFICATION):
        raise HTTPException(status_code=409, detail=f"A fill that is {fill.status} can't go on hold.")
    fill.status = FillStatus.ON_HOLD
    fill.hold_reason = payload.reason
    session.add(fill)
    session.commit()
    session.refresh(fill)
    return fill


@router.post("/{fill_id}/cancel")
def cancel(
    fill_id: int,
    payload: HoldIn | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    """Cancels the fill and returns any pulled units to the lot they came from."""
    fill = _load(session, fill_id)
    result = _guard(
        lambda: workflow.cancel(
            session, fill, reason=payload.reason if payload else "", user_id=user.id
        )
    )
    record_access(session, user, "cancel", "fill", fill_id)
    session.commit()
    return result


@router.post("/{fill_id}/owed", response_model=FillOut, status_code=201)
def owed(
    fill_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    """Queue the balance of a partial fill once stock is back."""
    fill = _load(session, fill_id)
    follow_up = _guard(lambda: workflow.owed_balance_fill(session, fill, user_id=user.id))
    session.commit()
    session.refresh(follow_up)
    return follow_up
