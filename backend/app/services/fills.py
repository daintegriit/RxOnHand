"""The fill workflow: a prescription moving from queue to customer.

    queued ──▶ in_progress ──▶ awaiting_verification ──▶ ready ──▶ picked_up
      │            │                    │                  │
      └────────────┴────────────────────┴──────────────────┴──▶ cancelled
      ▲            │                    │
      └── on_hold ─┴────────────────────┘   (rejected verification goes back)

Two controls are the reason this exists as a state machine rather than a flag:

1. **Stock commits when it is physically pulled**, not when the fill is queued
   and not when the customer arrives. Anything else means the shelf count and
   the shelf disagree, and every downstream number inherits the error.

2. **Whoever pulled it cannot be the one who verifies it.** A technician may
   queue, pull and bag; only a pharmacist signs off, and not on their own pull
   unless they are the only person working. That last exception is real in a
   small pharmacy, so it is a setting, not a hard block.
"""

from datetime import UTC, datetime

from sqlmodel import Session, select

from app.models import (
    Customer,
    DispenseEvent,
    Drug,
    Fill,
    FillStatus,
    Prescription,
    Role,
    User,
)
from app.services import allergy, inventory

TRANSITIONS: dict[FillStatus, set[FillStatus]] = {
    FillStatus.QUEUED: {FillStatus.IN_PROGRESS, FillStatus.ON_HOLD, FillStatus.CANCELLED},
    FillStatus.IN_PROGRESS: {
        FillStatus.AWAITING_VERIFICATION,
        FillStatus.ON_HOLD,
        FillStatus.CANCELLED,
    },
    FillStatus.AWAITING_VERIFICATION: {
        FillStatus.READY,
        FillStatus.IN_PROGRESS,  # pharmacist sent it back
        FillStatus.ON_HOLD,
        FillStatus.CANCELLED,
    },
    FillStatus.READY: {FillStatus.PICKED_UP, FillStatus.CANCELLED},
    FillStatus.ON_HOLD: {FillStatus.QUEUED, FillStatus.CANCELLED},
    FillStatus.PICKED_UP: set(),
    FillStatus.CANCELLED: set(),
}

OPEN_STATUSES = (
    FillStatus.QUEUED,
    FillStatus.IN_PROGRESS,
    FillStatus.AWAITING_VERIFICATION,
    FillStatus.READY,
    FillStatus.ON_HOLD,
)


class FillError(Exception):
    """Anything the counter did that the workflow won't allow."""


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _transition(fill: Fill, target: FillStatus) -> None:
    allowed = TRANSITIONS[fill.status]
    if target not in allowed:
        raise FillError(f"A fill that is {fill.status} can't move to {target}.")
    fill.status = target


def fills_used(session: Session, prescription_id: int) -> int:
    """Fills that actually reached a customer or are on their way to one."""
    rows = session.exec(
        select(Fill).where(
            Fill.prescription_id == prescription_id,
            Fill.status != FillStatus.CANCELLED,
        )
    ).all()
    return len(rows)


def create_fill(
    session: Session,
    *,
    store_id: int,
    customer_id: int,
    drug_id: int | None = None,
    prescription_id: int | None = None,
    quantity: int | None = None,
    note: str = "",
    user_id: int | None = None,
    owed_from_fill_id: int | None = None,
) -> Fill:
    """Accept a prescription into the queue. Nothing moves off the shelf yet."""
    if prescription_id is not None:
        prescription = session.get(Prescription, prescription_id)
        if prescription is None:
            raise FillError("That prescription doesn't exist.")
        if not prescription.is_active:
            raise FillError("That prescription is no longer active.")
        if prescription.customer_id != customer_id:
            raise FillError("That prescription belongs to a different customer.")
        if prescription.expires_at and prescription.expires_at < _now().date():
            raise FillError("That prescription expired. The prescriber needs to reissue it.")

        # The original fill uses the script itself; every fill after it burns a
        # refill. A balance owed from a partial is the same fill finishing.
        already = fills_used(session, prescription_id)
        consumes_refill = already > 0 and owed_from_fill_id is None

        if consumes_refill:
            # Refills already claimed by fills in the queue but not yet charged,
            # so queueing three at once can't overdraw a script with one refill.
            pending = len(
                session.exec(
                    select(Fill).where(
                        Fill.prescription_id == prescription_id,
                        Fill.status != FillStatus.CANCELLED,
                        Fill.consumes_refill == True,  # noqa: E712
                        Fill.refill_consumed == False,  # noqa: E712
                    )
                ).all()
            )
            if prescription.refills_remaining - pending <= 0:
                raise FillError("No refills left. The customer needs a new prescription.")

        drug_id = prescription.drug_id
        quantity = quantity or prescription.quantity_per_fill

    else:
        consumes_refill = False

    if drug_id is None or quantity is None:
        raise FillError("A walk-in fill needs both a drug and a quantity.")
    if quantity <= 0:
        raise FillError("Quantity must be positive.")

    fill = Fill(
        store_id=store_id,
        prescription_id=prescription_id,
        customer_id=customer_id,
        drug_id=drug_id,
        quantity_requested=quantity,
        note=note,
        created_by=user_id,
        owed_from_fill_id=owed_from_fill_id,
        consumes_refill=consumes_refill,
    )
    session.add(fill)
    session.flush()
    return fill


def pull_stock(
    session: Session,
    fill: Fill,
    *,
    user_id: int | None = None,
    allow_partial: bool = True,
) -> dict:
    """Take the units off the shelf, FEFO, and hand the fill to a pharmacist.

    A short shelf produces a partial fill rather than a failure: the customer
    gets what there is today and the balance is owed. Refusing to part-fill is
    the wrong default for someone who needs their medication this afternoon.
    """
    if fill.status not in (FillStatus.QUEUED, FillStatus.IN_PROGRESS):
        raise FillError(f"Stock can only be pulled for a queued fill, not one that is {fill.status}.")

    available = inventory.on_hand(session, fill.drug_id, fill.store_id)
    outstanding = fill.quantity_requested - fill.quantity_dispensed
    take = min(available, outstanding)

    if take <= 0:
        _transition(fill, FillStatus.ON_HOLD)
        fill.hold_reason = "Out of stock. Order placed or transfer needed."
        session.add(fill)
        return {"dispensed": 0, "owed": outstanding, "status": fill.status}

    if take < outstanding and not allow_partial:
        _transition(fill, FillStatus.ON_HOLD)
        fill.hold_reason = f"Only {available} units on hand; partial fill was declined."
        session.add(fill)
        return {"dispensed": 0, "owed": outstanding, "status": fill.status}

    if fill.status == FillStatus.QUEUED:
        _transition(fill, FillStatus.IN_PROGRESS)

    inventory.dispense(
        session,
        store_id=fill.store_id,
        drug_id=fill.drug_id,
        quantity=take,
        customer_id=fill.customer_id,
        prescription_id=fill.prescription_id,
        fill_id=fill.id,
        user_id=user_id,
    )

    fill.quantity_dispensed += take
    fill.filled_at = _now()
    fill.filled_by = user_id

    # The refill is charged once units actually leave the shelf, not at queue time.
    if fill.consumes_refill and not fill.refill_consumed:
        prescription = session.get(Prescription, fill.prescription_id)
        if prescription and prescription.refills_remaining > 0:
            prescription.refills_remaining -= 1
            session.add(prescription)
        fill.refill_consumed = True

    _transition(fill, FillStatus.AWAITING_VERIFICATION)
    session.add(fill)

    owed = fill.quantity_requested - fill.quantity_dispensed
    return {"dispensed": take, "owed": owed, "status": fill.status, "partial": owed > 0}


def verify(session: Session, fill: Fill, *, pharmacist: User, allow_self_check: bool = False) -> Fill:
    """Pharmacist sign-off. This is the check that makes the fill legal to hand over."""
    if pharmacist.role not in (Role.PHARMACIST, Role.ADMIN):
        raise FillError("Only a pharmacist can verify a fill.")
    if fill.filled_by == pharmacist.id and not allow_self_check:
        raise FillError(
            "The person who pulled this fill can't also verify it. "
            "Have another pharmacist check it, or record a self-check explicitly."
        )
    _transition(fill, FillStatus.READY)
    fill.verified_at = _now()
    fill.verified_by = pharmacist.id
    session.add(fill)
    return fill


def reject(session: Session, fill: Fill, *, reason: str) -> Fill:
    """Verification failed. Back to the bench with a reason attached."""
    _transition(fill, FillStatus.IN_PROGRESS)
    fill.note = f"{fill.note}\nRejected at verification: {reason}".strip()
    fill.verified_at = None
    fill.verified_by = None
    session.add(fill)
    return fill


def hand_over(session: Session, fill: Fill) -> Fill:
    _transition(fill, FillStatus.PICKED_UP)
    fill.picked_up_at = _now()
    session.add(fill)
    return fill


def cancel(session: Session, fill: Fill, *, reason: str = "", user_id: int | None = None) -> dict:
    """Cancel a fill and put any pulled units back on the shelf.

    Units go back to the lot they came from, the dispense events are voided
    rather than deleted, and a consumed refill is handed back.
    """
    events = session.exec(select(DispenseEvent).where(DispenseEvent.fill_id == fill.id)).all()
    returned = inventory.return_to_stock(
        session, events=events, user_id=user_id, reference=f"cancel:fill:{fill.id}"
    )

    if fill.refill_consumed and fill.prescription_id:
        prescription = session.get(Prescription, fill.prescription_id)
        if prescription:
            prescription.refills_remaining += 1
            session.add(prescription)
        fill.refill_consumed = False

    _transition(fill, FillStatus.CANCELLED)
    fill.cancelled_at = _now()
    fill.quantity_dispensed = 0
    if reason:
        fill.note = f"{fill.note}\nCancelled: {reason}".strip()
    session.add(fill)
    return {"returned_units": returned, "status": fill.status}


def owed_balance_fill(session: Session, fill: Fill, *, user_id: int | None = None) -> Fill:
    """Queue the remainder of a partial fill as its own piece of work."""
    owed = fill.quantity_requested - fill.quantity_dispensed
    if owed <= 0:
        raise FillError("Nothing is owed on that fill.")
    return create_fill(
        session,
        store_id=fill.store_id,
        customer_id=fill.customer_id,
        drug_id=fill.drug_id,
        prescription_id=fill.prescription_id,
        quantity=owed,
        note=f"Balance owed from fill #{fill.id}.",
        user_id=user_id,
        owed_from_fill_id=fill.id,
    )


def queue_view(session: Session, store_id: int) -> list[dict]:
    """The counter's work list, oldest first, with the names filled in."""
    fills = session.exec(
        select(Fill)
        .where(Fill.store_id == store_id, Fill.status.in_(OPEN_STATUSES))
        .order_by(Fill.created_at)
    ).all()

    drugs = {d.id: d for d in session.exec(select(Drug)).all()}
    customers = {c.id: c for c in session.exec(select(Customer)).all()}
    rows = []
    for fill in fills:
        drug = drugs.get(fill.drug_id)
        customer = customers.get(fill.customer_id)

        # A cheap allergy read on the queue itself. The full check lives at
        # /api/fills/{id}/clinical; this exists so a pharmacist sees there is
        # a reason to look before deciding whether to look.
        allergy_state = "unknown"
        if drug is not None and customer is not None:
            checked = allergy.check(customer.allergies, drug.name, drug.pharm_classes)
            if checked.conflicts:
                allergy_state = "conflict"
            elif checked.is_clear:
                allergy_state = "clear"

        rows.append(
            {
                **fill.model_dump(),
                "drug_name": drug.name if drug else None,
                "drug_strength": drug.strength if drug else None,
                "controlled_schedule": drug.controlled_schedule if drug else None,
                "owed": fill.quantity_requested - fill.quantity_dispensed,
                # clear | conflict | unknown. "unknown" is deliberately not
                # "clear": an allergy the system could not interpret is a
                # reason to look, not a reason to proceed.
                "allergy_state": allergy_state,
            }
        )
    return rows
