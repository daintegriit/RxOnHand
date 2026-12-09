"""Ordering: the loop from recommendation to stock on the shelf."""

from datetime import date, datetime, timedelta

import pytest
from sqlmodel import select

from app.models import (
    Batch,
    Customer,
    Drug,
    Fill,
    FillStatus,
    POStatus,
    PurchaseOrderLine,
    Role,
    Store,
    Supplier,
    User,
)
from app.services import fills as fill_workflow
from app.services import inventory, purchasing


@pytest.fixture
def shop(session):
    store = Store(
        name="Massapequa Park", street="205 Park Blvd", city="Massapequa Park", state="NY",
        postal_code="11762", latitude=40.6807, longitude=-73.4740,
    )
    supplier = Supplier(name="Meridian Wholesale", lead_time_days=4, min_order_units=1)
    session.add_all([store, supplier])
    session.commit()
    session.refresh(store)
    session.refresh(supplier)

    drug = Drug(
        ndc_code="11111-111-11", name="Testazole", generic_name="testazole", form="tablet",
        strength="10 mg", unit_cost=0.5, unit_price=2.0, supplier_id=supplier.id,
        lead_time_days=4,
    )
    customer = Customer(first_name="Ana", last_name="Duarte", date_of_birth=date(1970, 4, 2))
    user = User(email="p@x", full_name="Pharm", hashed_password="x", role=Role.PHARMACIST, store_id=store.id)
    session.add_all([drug, customer, user])
    session.commit()
    for obj in (drug, customer, user):
        session.refresh(obj)

    return {"store": store, "supplier": supplier, "drug": drug, "customer": customer, "user": user}


def build_history(session, shop, days: int = 120, per_day: int = 10, leave_on_hand: int = 20):
    """Steady demand, ending with the shelf nearly empty."""
    total = days * per_day + leave_on_hand
    start = date.today() - timedelta(days=days)
    inventory.receive_stock(
        session, store_id=shop["store"].id, drug_id=shop["drug"].id, lot_number="HIST",
        quantity=total, expiry_date=date.today() + timedelta(days=500), unit_cost=0.5,
        occurred_at=datetime.combine(start, datetime.min.time()),
    )
    for offset in range(days):
        day = start + timedelta(days=offset)
        inventory.dispense(
            session, store_id=shop["store"].id, drug_id=shop["drug"].id, quantity=per_day,
            customer_id=shop["customer"].id,
            occurred_at=datetime.combine(day, datetime.min.time()),
        )
    session.commit()


def draft(session, shop, quantity: int = 200):
    order = purchasing.create_order(
        session,
        store_id=shop["store"].id,
        supplier_id=shop["supplier"].id,
        lines=[{"drug_id": shop["drug"].id, "quantity": quantity}],
        user_id=shop["user"].id,
    )
    session.commit()
    return order


def first_line(session, order) -> PurchaseOrderLine:
    return session.exec(
        select(PurchaseOrderLine).where(PurchaseOrderLine.purchase_order_id == order.id)
    ).first()


# --- suggestions ----------------------------------------------------------


def test_a_drug_below_its_reorder_point_is_suggested(session, shop):
    build_history(session, shop)

    rows = purchasing.suggestions(session, shop["store"].id)

    assert len(rows) == 1
    row = rows[0]
    assert row["drug_id"] == shop["drug"].id
    assert row["supplier_name"] == "Meridian Wholesale"
    assert row["recommended_units"] > 0
    assert row["confidence"] in ("low", "medium", "high")


def test_a_well_stocked_drug_is_not_suggested(session, shop):
    build_history(session, shop, leave_on_hand=5000)

    assert purchasing.suggestions(session, shop["store"].id) == []


def test_a_supplier_minimum_raises_the_quantity(session, shop):
    shop["supplier"].min_order_units = 9999
    session.add(shop["supplier"])
    session.commit()
    build_history(session, shop)

    assert purchasing.suggestions(session, shop["store"].id)[0]["recommended_units"] == 9999


# --- the order lifecycle --------------------------------------------------


def test_an_order_starts_as_a_draft_and_promises_nothing(session, shop):
    order = draft(session, shop)

    assert order.status == POStatus.DRAFT
    assert order.submitted_at is None
    assert order.expected_at is None


def test_submitting_sets_an_expected_date_from_the_supplier_lead_time(session, shop):
    order = draft(session, shop)
    purchasing.submit(session, order)
    session.commit()

    assert order.status == POStatus.SUBMITTED
    assert order.expected_at == date.today() + timedelta(days=4)


def test_a_draft_cannot_receive_stock(session, shop):
    order = draft(session, shop)
    line = first_line(session, order)

    with pytest.raises(purchasing.PurchasingError, match="Submit it first"):
        purchasing.receive(session, order, [
            {"line_id": line.id, "quantity": 10, "lot_number": "A",
             "expiry_date": date.today() + timedelta(days=200)},
        ])


def test_receiving_creates_a_lot_and_closes_the_order(session, shop):
    order = draft(session, shop, quantity=200)
    purchasing.submit(session, order)
    session.commit()
    line = first_line(session, order)

    result = purchasing.receive(session, order, [
        {"line_id": line.id, "quantity": 200, "lot_number": "LOT-9", "unit_cost": 0.55,
         "expiry_date": date.today() + timedelta(days=400)},
    ])
    session.commit()

    assert result["status"] == POStatus.RECEIVED
    assert order.closed_at is not None
    assert inventory.on_hand(session, shop["drug"].id, shop["store"].id) == 200

    batch = session.exec(select(Batch).where(Batch.lot_number == "LOT-9")).first()
    assert batch.unit_cost == 0.55
    assert batch.expiry_date == date.today() + timedelta(days=400)


def test_a_short_shipment_leaves_the_order_partial(session, shop):
    order = draft(session, shop, quantity=200)
    purchasing.submit(session, order)
    session.commit()
    line = first_line(session, order)

    purchasing.receive(session, order, [
        {"line_id": line.id, "quantity": 120, "lot_number": "PART",
         "expiry_date": date.today() + timedelta(days=300)},
    ])
    session.commit()

    assert order.status == POStatus.PARTIAL
    assert first_line(session, order).quantity_received == 120
    assert order.closed_at is None

    purchasing.close_short(session, order, reason="Wholesaler back-ordered the rest")
    session.commit()
    assert order.status == POStatus.RECEIVED


def test_over_receiving_is_refused(session, shop):
    order = draft(session, shop, quantity=100)
    purchasing.submit(session, order)
    session.commit()
    line = first_line(session, order)

    with pytest.raises(purchasing.PurchasingError, match="still outstanding"):
        purchasing.receive(session, order, [
            {"line_id": line.id, "quantity": 101, "lot_number": "OVER",
             "expiry_date": date.today() + timedelta(days=300)},
        ])


def test_a_receipt_without_a_lot_number_is_refused(session, shop):
    """Units with no lot can't do FEFO, expiry or recalls. Don't let them on the shelf."""
    order = draft(session, shop)
    purchasing.submit(session, order)
    session.commit()
    line = first_line(session, order)

    with pytest.raises(purchasing.PurchasingError, match="lot number"):
        purchasing.receive(session, order, [
            {"line_id": line.id, "quantity": 10, "lot_number": "",
             "expiry_date": date.today() + timedelta(days=300)},
        ])


def test_an_already_expired_lot_is_refused(session, shop):
    order = draft(session, shop)
    purchasing.submit(session, order)
    session.commit()
    line = first_line(session, order)

    with pytest.raises(purchasing.PurchasingError, match="already expired"):
        purchasing.receive(session, order, [
            {"line_id": line.id, "quantity": 10, "lot_number": "DEAD",
             "expiry_date": date.today() - timedelta(days=1)},
        ])


def test_a_partially_received_order_cannot_be_cancelled(session, shop):
    order = draft(session, shop, quantity=200)
    purchasing.submit(session, order)
    session.commit()
    line = first_line(session, order)
    purchasing.receive(session, order, [
        {"line_id": line.id, "quantity": 50, "lot_number": "P1",
         "expiry_date": date.today() + timedelta(days=300)},
    ])
    session.commit()

    with pytest.raises(purchasing.PurchasingError, match="Close it short"):
        purchasing.cancel(session, order)


def test_a_line_from_another_supplier_is_refused(session, shop):
    other = Supplier(name="Keystone", lead_time_days=9)
    session.add(other)
    session.commit()
    session.refresh(other)

    with pytest.raises(purchasing.PurchasingError, match="different supplier"):
        purchasing.create_order(
            session, store_id=shop["store"].id, supplier_id=other.id,
            lines=[{"drug_id": shop["drug"].id, "quantity": 10}],
        )


# --- the loop closing -----------------------------------------------------


def test_receiving_releases_a_fill_that_was_waiting_on_stock(session, shop):
    """The whole point: a held fill goes back in the queue when its stock lands."""
    fill = fill_workflow.create_fill(
        session, store_id=shop["store"].id, customer_id=shop["customer"].id,
        drug_id=shop["drug"].id, quantity=30,
    )
    session.commit()
    fill_workflow.pull_stock(session, fill, user_id=shop["user"].id)
    session.commit()
    assert fill.status == FillStatus.ON_HOLD

    order = draft(session, shop, quantity=100)
    purchasing.submit(session, order)
    session.commit()
    line = first_line(session, order)

    result = purchasing.receive(session, order, [
        {"line_id": line.id, "quantity": 100, "lot_number": "ARRIVED",
         "expiry_date": date.today() + timedelta(days=365)},
    ])
    session.commit()

    assert result["fills_released"] == [fill.id]
    assert fill.status == FillStatus.QUEUED
    assert fill.hold_reason is None


def test_a_clinical_hold_is_not_released_by_a_shipment(session, shop):
    """A question for the prescriber has nothing to do with the wholesaler."""
    fill = fill_workflow.create_fill(
        session, store_id=shop["store"].id, customer_id=shop["customer"].id,
        drug_id=shop["drug"].id, quantity=30,
    )
    session.commit()
    fill.status = FillStatus.ON_HOLD
    fill.hold_reason = "Waiting on the prescriber to confirm the dose"
    session.add(fill)
    session.commit()

    order = draft(session, shop, quantity=100)
    purchasing.submit(session, order)
    session.commit()
    line = first_line(session, order)
    result = purchasing.receive(session, order, [
        {"line_id": line.id, "quantity": 100, "lot_number": "ARRIVED",
         "expiry_date": date.today() + timedelta(days=365)},
    ])
    session.commit()

    assert result["fills_released"] == []
    assert session.get(Fill, fill.id).status == FillStatus.ON_HOLD
