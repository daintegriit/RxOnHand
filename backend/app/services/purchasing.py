"""Ordering: the half of the loop that turns a recommendation into stock.

Without this, the forecaster says "order 240 units" into the void and a fill
sits on hold waiting for stock nobody ordered. The chain is:

    forecast → suggestion → draft order → submitted → received
                                                          │
                                     held fills for that drug release ◀┘

Two deliberate choices:

- **A suggestion is not an order.** Nothing is ordered automatically. The
  forecaster proposes, a human commits. Auto-ordering is a reasonable feature
  later, but only once someone has watched these numbers for a season.
- **Receiving is per line, with a lot number and expiry.** A shipment that
  arrives without those can't be booked in, because everything downstream -
  FEFO, expiry projection, recall matching - is lot-shaped.
"""

from datetime import UTC, date, datetime, timedelta

from sqlmodel import Session, select

from app.ai import MODULES
from app.core.config import settings
from app.models import (
    Drug,
    Fill,
    FillStatus,
    POStatus,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    today,
)
from app.services import inventory


class PurchasingError(Exception):
    """The order can't move that way."""


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def suggestions(session: Session, store_id: int) -> list[dict]:
    """What the forecaster thinks this counter should order, grouped by supplier.

    Only items already at or below their reorder point appear. Everything here
    carries the backtest confidence that produced it, so a low-confidence
    recommendation is visibly low-confidence at the moment of committing money.
    """
    drugs = session.exec(select(Drug).where(Drug.is_active == True)).all()  # noqa: E712
    suppliers = {s.id: s for s in session.exec(select(Supplier)).all()}
    rows = []

    for drug in drugs:
        result = MODULES["forecasting"].run(session, drug_id=drug.id, store_id=store_id)
        data = result["data"]
        if not data.get("should_order_now") or data.get("recommended_order_units", 0) <= 0:
            continue

        supplier = suppliers.get(drug.supplier_id)
        units = data["recommended_order_units"]
        if supplier and supplier.min_order_units > units:
            units = supplier.min_order_units

        backtest = data.get("backtest", {})
        rows.append(
            {
                "drug_id": drug.id,
                "drug_name": drug.name,
                "strength": drug.strength,
                "supplier_id": drug.supplier_id,
                "supplier_name": supplier.name if supplier else "No supplier set",
                "on_hand": data["on_hand"],
                "reorder_point": data["reorder_point"],
                "days_of_supply": data.get("days_of_supply"),
                "lead_time_days": data["lead_time_days"],
                "recommended_units": units,
                "unit_cost": drug.unit_cost,
                "estimated_cost": round(units * drug.unit_cost, 2),
                "confidence": result["confidence"],
                "beats_baseline": backtest.get("beats_baseline"),
                "forecast_note": (
                    f"{data['mean_daily_demand']}/day, reorder point "
                    f"{data['reorder_point']}, {result['confidence']} confidence"
                ),
            }
        )

    rows.sort(key=lambda r: (r["days_of_supply"] is None, r["days_of_supply"]))
    return rows


def create_order(
    session: Session,
    *,
    store_id: int,
    supplier_id: int,
    lines: list[dict],
    note: str = "",
    user_id: int | None = None,
) -> PurchaseOrder:
    """Draft an order. Nothing is promised to anyone until it's submitted."""
    if not lines:
        raise PurchasingError("An order needs at least one line.")

    supplier = session.get(Supplier, supplier_id)
    if supplier is None:
        raise PurchasingError("No supplier with that id.")

    order = PurchaseOrder(
        store_id=store_id, supplier_id=supplier_id, note=note, created_by=user_id
    )
    session.add(order)
    session.flush()

    for line in lines:
        drug = session.get(Drug, line["drug_id"])
        if drug is None:
            raise PurchasingError(f"No drug with id {line['drug_id']}.")
        if drug.supplier_id not in (None, supplier_id):
            raise PurchasingError(
                f"{drug.name} comes from a different supplier. Put it on its own order."
            )
        quantity = int(line["quantity"])
        if quantity <= 0:
            raise PurchasingError("Line quantities must be positive.")

        session.add(
            PurchaseOrderLine(
                purchase_order_id=order.id,
                drug_id=drug.id,
                quantity_ordered=quantity,
                unit_cost=line.get("unit_cost", drug.unit_cost),
                forecast_note=line.get("forecast_note", ""),
            )
        )

    return order


def submit(session: Session, order: PurchaseOrder) -> PurchaseOrder:
    if order.status != POStatus.DRAFT:
        raise PurchasingError(f"An order that is {order.status} can't be submitted again.")
    supplier = session.get(Supplier, order.supplier_id)
    lead_time = supplier.lead_time_days if supplier else settings.default_lead_time_days

    order.status = POStatus.SUBMITTED
    order.submitted_at = _now()
    order.expected_at = today() + timedelta(days=lead_time)
    session.add(order)
    return order


def receive(
    session: Session,
    order: PurchaseOrder,
    receipts: list[dict],
    *,
    user_id: int | None = None,
) -> dict:
    """Book a shipment in against its order lines.

    Each receipt needs a lot number and expiry: without them the units can't
    take part in FEFO picking, expiry projection, or a recall, which makes them
    worse than useless on the shelf.
    """
    if order.status not in (POStatus.SUBMITTED, POStatus.PARTIAL):
        raise PurchasingError(
            f"An order that is {order.status} can't receive stock. Submit it first."
        )

    lines = {
        line.id: line
        for line in session.exec(
            select(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == order.id)
        ).all()
    }
    booked, released_fills = [], []

    for receipt in receipts:
        line = lines.get(receipt["line_id"])
        if line is None:
            raise PurchasingError(f"Line {receipt['line_id']} isn't on this order.")

        quantity = int(receipt["quantity"])
        if quantity <= 0:
            raise PurchasingError("Received quantity must be positive.")
        outstanding = line.quantity_ordered - line.quantity_received
        if quantity > outstanding:
            raise PurchasingError(
                f"Only {outstanding} units are still outstanding on that line. "
                "Amend the order if the wholesaler over-shipped."
            )
        if not receipt.get("lot_number") or not receipt.get("expiry_date"):
            raise PurchasingError("Every receipt needs a lot number and an expiry date.")

        expiry = receipt["expiry_date"]
        if isinstance(expiry, str):
            expiry = date.fromisoformat(expiry)
        if expiry <= today():
            raise PurchasingError("That lot is already expired. Don't book it in; return it.")

        batch = inventory.receive_stock(
            session,
            store_id=order.store_id,
            drug_id=line.drug_id,
            lot_number=receipt["lot_number"],
            quantity=quantity,
            expiry_date=expiry,
            unit_cost=receipt.get("unit_cost", line.unit_cost),
            user_id=user_id,
        )
        line.quantity_received += quantity
        session.add(line)
        booked.append(
            {
                "line_id": line.id,
                "drug_id": line.drug_id,
                "batch_id": batch.id,
                "units": quantity,
                "lot_number": receipt["lot_number"],
            }
        )
        released_fills += release_held_fills(session, store_id=order.store_id, drug_id=line.drug_id)

    complete = all(l.quantity_received >= l.quantity_ordered for l in lines.values())
    order.status = POStatus.RECEIVED if complete else POStatus.PARTIAL
    if complete:
        order.closed_at = _now()
    session.add(order)

    return {
        "order_id": order.id,
        "status": order.status,
        "lines_booked": booked,
        "fills_released": released_fills,
    }


def release_held_fills(session: Session, *, store_id: int, drug_id: int) -> list[int]:
    """Stock landed, so fills waiting on it go back in the queue.

    Only fills held for stock reasons. A fill on hold because of a question for
    the prescriber has nothing to do with the shipment, and reviving it would
    put a clinical hold back on the bench without anyone deciding to.
    """
    held = session.exec(
        select(Fill).where(
            Fill.store_id == store_id,
            Fill.drug_id == drug_id,
            Fill.status == FillStatus.ON_HOLD,
        )
    ).all()

    released = []
    for fill in held:
        if fill.hold_reason and "stock" not in fill.hold_reason.lower():
            continue
        fill.status = FillStatus.QUEUED
        fill.hold_reason = None
        fill.note = f"{fill.note}\nStock arrived; returned to the queue.".strip()
        session.add(fill)
        released.append(fill.id)
    return released


def cancel(session: Session, order: PurchaseOrder, *, reason: str = "") -> PurchaseOrder:
    if order.status in (POStatus.RECEIVED, POStatus.CANCELLED):
        raise PurchasingError(f"An order that is {order.status} can't be cancelled.")
    if order.status == POStatus.PARTIAL:
        raise PurchasingError(
            "Some of this order already arrived. Close it short instead of cancelling it."
        )
    order.status = POStatus.CANCELLED
    order.closed_at = _now()
    if reason:
        order.note = f"{order.note}\nCancelled: {reason}".strip()
    session.add(order)
    return order


def close_short(session: Session, order: PurchaseOrder, *, reason: str = "") -> PurchaseOrder:
    """The wholesaler can't supply the rest. Stop waiting on it."""
    if order.status != POStatus.PARTIAL:
        raise PurchasingError("Only a partially received order can be closed short.")
    order.status = POStatus.RECEIVED
    order.closed_at = _now()
    order.note = f"{order.note}\nClosed short: {reason or 'balance not supplied'}".strip()
    session.add(order)
    return order


def order_view(session: Session, order: PurchaseOrder) -> dict:
    lines = session.exec(
        select(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == order.id)
    ).all()
    drugs = {d.id: d for d in session.exec(select(Drug)).all()}
    supplier = session.get(Supplier, order.supplier_id)

    return {
        **order.model_dump(),
        "supplier_name": supplier.name if supplier else None,
        "total_cost": round(sum(l.quantity_ordered * l.unit_cost for l in lines), 2),
        "lines": [
            {
                **line.model_dump(),
                "drug_name": drugs[line.drug_id].name if line.drug_id in drugs else None,
                "strength": drugs[line.drug_id].strength if line.drug_id in drugs else None,
                "outstanding": line.quantity_ordered - line.quantity_received,
            }
            for line in lines
        ],
    }
