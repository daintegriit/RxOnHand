"""Stock movement. Everything that changes a quantity goes through here.

All quantities are scoped to a store. There is no such thing as "on hand" for
the chain as a whole in an operational sense - a customer can only collect from
one counter - so store_id is a required argument everywhere, and the rollup
across stores is a separate, explicit call.
"""

from datetime import UTC, date, datetime

from sqlmodel import Session, select

from app.models import Batch, DispenseEvent, Drug, InventoryTxn, StorePrice, TxnReason


class InsufficientStock(Exception):
    def __init__(self, drug_id: int, store_id: int, requested: int, available: int):
        self.drug_id, self.store_id = drug_id, store_id
        self.requested, self.available = requested, available
        super().__init__(
            f"drug {drug_id} at store {store_id}: requested {requested}, available {available}"
        )


def price_for(session: Session, drug_id: int, store_id: int) -> float:
    override = session.exec(
        select(StorePrice).where(StorePrice.drug_id == drug_id, StorePrice.store_id == store_id)
    ).first()
    if override:
        return override.unit_price
    drug = session.get(Drug, drug_id)
    return drug.unit_price if drug else 0.0


def on_hand(session: Session, drug_id: int, store_id: int, as_of: date | None = None) -> int:
    """Sellable units: not expired, not quarantined by a recall."""
    as_of = as_of or date.today()
    batches = session.exec(
        select(Batch).where(
            Batch.drug_id == drug_id,
            Batch.store_id == store_id,
            Batch.quantity_on_hand > 0,
            Batch.quarantined == False,  # noqa: E712
            Batch.expiry_date >= as_of,
        )
    ).all()
    return sum(b.quantity_on_hand for b in batches)


def on_hand_by_store(session: Session, drug_id: int, as_of: date | None = None) -> dict[int, int]:
    as_of = as_of or date.today()
    batches = session.exec(
        select(Batch).where(
            Batch.drug_id == drug_id,
            Batch.quantity_on_hand > 0,
            Batch.quarantined == False,  # noqa: E712
            Batch.expiry_date >= as_of,
        )
    ).all()
    totals: dict[int, int] = {}
    for batch in batches:
        totals[batch.store_id] = totals.get(batch.store_id, 0) + batch.quantity_on_hand
    return totals


def pickable_batches(session: Session, drug_id: int, store_id: int, as_of: date | None = None) -> list[Batch]:
    """First-Expiry-First-Out: dispense the lot that dies first, skipping dead and held lots."""
    as_of = as_of or date.today()
    batches = session.exec(
        select(Batch)
        .where(
            Batch.drug_id == drug_id,
            Batch.store_id == store_id,
            Batch.quantity_on_hand > 0,
            Batch.quarantined == False,  # noqa: E712
        )
        .order_by(Batch.expiry_date)
    ).all()
    return [b for b in batches if b.expiry_date >= as_of]


def receive_stock(
    session: Session,
    *,
    store_id: int,
    drug_id: int,
    lot_number: str,
    quantity: int,
    expiry_date: date,
    unit_cost: float = 0.0,
    user_id: int | None = None,
    occurred_at: datetime | None = None,
) -> Batch:
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    batch = Batch(
        store_id=store_id,
        drug_id=drug_id,
        lot_number=lot_number,
        quantity_on_hand=quantity,
        quantity_received=quantity,
        expiry_date=expiry_date,
        unit_cost=unit_cost,
        **({"received_at": occurred_at} if occurred_at else {}),
    )
    session.add(batch)
    session.flush()
    session.add(
        InventoryTxn(
            store_id=store_id,
            drug_id=drug_id,
            batch_id=batch.id,
            qty_delta=quantity,
            reason=TxnReason.RECEIPT,
            reference=lot_number,
            created_by=user_id,
            **({"created_at": occurred_at} if occurred_at else {}),
        )
    )
    return batch


def dispense(
    session: Session,
    *,
    store_id: int,
    drug_id: int,
    quantity: int,
    customer_id: int | None = None,
    prescription_id: int | None = None,
    fill_id: int | None = None,
    user_id: int | None = None,
    occurred_at: datetime | None = None,
) -> list[DispenseEvent]:
    """Fill a quantity across lots in FEFO order. Splits across lots when needed.

    occurred_at exists so the simulator and any back-dated correction write a
    truthful ledger; production callers leave it None.
    """
    if quantity <= 0:
        raise ValueError("quantity must be positive")

    as_of = occurred_at.date() if occurred_at else None
    batches = pickable_batches(session, drug_id, store_id, as_of=as_of)
    available = sum(b.quantity_on_hand for b in batches)
    if available < quantity:
        raise InsufficientStock(drug_id, store_id, quantity, available)

    price = price_for(session, drug_id, store_id)
    events: list[DispenseEvent] = []
    remaining = quantity

    for batch in batches:
        if remaining == 0:
            break
        take = min(batch.quantity_on_hand, remaining)
        batch.quantity_on_hand -= take
        remaining -= take
        session.add(batch)

        event = DispenseEvent(
            store_id=store_id,
            fill_id=fill_id,
            prescription_id=prescription_id,
            customer_id=customer_id,
            drug_id=drug_id,
            batch_id=batch.id,
            quantity=take,
            unit_price=price,
            dispensed_by=user_id,
            **({"dispensed_at": occurred_at} if occurred_at else {}),
        )
        session.add(event)
        session.flush()
        session.add(
            InventoryTxn(
                store_id=store_id,
                drug_id=drug_id,
                batch_id=batch.id,
                qty_delta=-take,
                reason=TxnReason.DISPENSE,
                reference=f"dispense:{event.id}",
                created_by=user_id,
                **({"created_at": occurred_at} if occurred_at else {}),
            )
        )
        events.append(event)

    return events


def return_to_stock(
    session: Session,
    *,
    events: list[DispenseEvent],
    user_id: int | None = None,
    reference: str = "",
) -> int:
    """Put units back on the shelf after a cancelled fill.

    Returns to the lot they came from, not to whichever lot is convenient: the
    expiry date travels with the units, and putting them anywhere else would
    quietly corrupt the expiry projection.
    """
    returned = 0
    for event in events:
        if event.voided_at is not None:
            continue
        batch = session.get(Batch, event.batch_id)
        if batch is None:
            continue
        batch.quantity_on_hand += event.quantity
        session.add(batch)
        session.add(
            InventoryTxn(
                store_id=event.store_id,
                drug_id=event.drug_id,
                batch_id=batch.id,
                qty_delta=event.quantity,
                reason=TxnReason.RETURN,
                reference=reference or f"void:dispense:{event.id}",
                created_by=user_id,
            )
        )
        event.voided_at = datetime.now(UTC).replace(tzinfo=None)
        session.add(event)
        returned += event.quantity
    return returned


def write_off_expired(session: Session, store_id: int | None = None, as_of: date | None = None) -> list[dict]:
    """Zero out lots past expiry and record the loss. Run nightly."""
    as_of = as_of or date.today()
    statement = select(Batch).where(Batch.expiry_date < as_of, Batch.quantity_on_hand > 0)
    if store_id is not None:
        statement = statement.where(Batch.store_id == store_id)

    written = []
    for batch in session.exec(statement).all():
        qty = batch.quantity_on_hand
        session.add(
            InventoryTxn(
                store_id=batch.store_id,
                drug_id=batch.drug_id,
                batch_id=batch.id,
                qty_delta=-qty,
                reason=TxnReason.WASTE_EXPIRED,
                reference=batch.lot_number,
            )
        )
        batch.quantity_on_hand = 0
        session.add(batch)
        written.append(
            {
                "batch_id": batch.id,
                "store_id": batch.store_id,
                "drug_id": batch.drug_id,
                "units": qty,
                "cost": round(qty * batch.unit_cost, 2),
            }
        )
    return written
