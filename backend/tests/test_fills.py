"""The fill workflow. These tests are mostly about what the counter must NOT do."""

from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.models import (
    Customer,
    DispenseEvent,
    Drug,
    FillStatus,
    InventoryTxn,
    Prescription,
    Role,
    Store,
    TxnReason,
    User,
    today,
)
from app.services import fills as workflow
from app.services import inventory


@pytest.fixture
def counter(session):
    """A store with one drug, one customer, one script, and two staff."""
    store = Store(
        name="Lindenhurst", street="1 Wellwood Ave", city="Lindenhurst", state="NY",
        postal_code="11757", latitude=40.6862, longitude=-73.3737,
    )
    drug = Drug(
        ndc_code="11111-111-11", name="Testazole", generic_name="testazole",
        form="tablet", strength="10 mg", unit_cost=0.5, unit_price=2.0,
    )
    customer = Customer(first_name="Ana", last_name="Duarte", date_of_birth=date(1970, 4, 2))
    session.add_all([store, drug, customer])
    session.commit()
    session.refresh(store)
    session.refresh(drug)
    session.refresh(customer)

    tech = User(email="t@x", full_name="Tech", hashed_password="x", role=Role.TECHNICIAN, store_id=store.id)
    pharmacist = User(email="p@x", full_name="Pharm", hashed_password="x", role=Role.PHARMACIST, store_id=store.id)
    session.add_all([tech, pharmacist])
    session.commit()
    session.refresh(tech)
    session.refresh(pharmacist)

    script = Prescription(
        customer_id=customer.id, drug_id=drug.id, prescriber_name="Dr. Brenner",
        quantity_per_fill=30, days_supply=30, refills_remaining=2,
    )
    session.add(script)
    session.commit()
    session.refresh(script)

    return {
        "store": store, "drug": drug, "customer": customer,
        "tech": tech, "pharmacist": pharmacist, "script": script,
    }


def stock(session, counter, units: int, expiry_days: int = 300, lot: str = "A"):
    inventory.receive_stock(
        session, store_id=counter["store"].id, drug_id=counter["drug"].id,
        lot_number=lot, quantity=units, expiry_date=today() + timedelta(days=expiry_days),
        unit_cost=0.5,
    )
    session.commit()


def queue_fill(session, counter, **kwargs):
    fill = workflow.create_fill(
        session,
        store_id=counter["store"].id,
        customer_id=counter["customer"].id,
        prescription_id=counter["script"].id,
        user_id=counter["tech"].id,
        **kwargs,
    )
    session.commit()
    return fill


# --- the happy path -------------------------------------------------------


def test_queueing_a_fill_moves_no_stock(session, counter):
    stock(session, counter, 100)
    fill = queue_fill(session, counter)

    assert fill.status == FillStatus.QUEUED
    assert fill.quantity_requested == 30  # inherited from the prescription
    assert inventory.on_hand(session, counter["drug"].id, counter["store"].id) == 100


def test_full_path_queue_to_pickup(session, counter):
    stock(session, counter, 100)
    fill = queue_fill(session, counter)

    result = workflow.pull_stock(session, fill, user_id=counter["tech"].id)
    session.commit()
    assert result["dispensed"] == 30
    assert fill.status == FillStatus.AWAITING_VERIFICATION
    assert inventory.on_hand(session, counter["drug"].id, counter["store"].id) == 70

    workflow.verify(session, fill, pharmacist=counter["pharmacist"])
    session.commit()
    assert fill.status == FillStatus.READY
    assert fill.verified_by == counter["pharmacist"].id

    workflow.hand_over(session, fill)
    session.commit()
    assert fill.status == FillStatus.PICKED_UP
    assert fill.picked_up_at is not None


# --- the controls ---------------------------------------------------------


def test_a_technician_cannot_verify(session, counter):
    stock(session, counter, 100)
    fill = queue_fill(session, counter)
    workflow.pull_stock(session, fill, user_id=counter["tech"].id)
    session.commit()

    with pytest.raises(workflow.FillError, match="pharmacist"):
        workflow.verify(session, fill, pharmacist=counter["tech"])


def test_the_person_who_pulled_cannot_verify_their_own_fill(session, counter):
    stock(session, counter, 100)
    fill = queue_fill(session, counter)
    workflow.pull_stock(session, fill, user_id=counter["pharmacist"].id)
    session.commit()

    with pytest.raises(workflow.FillError, match="can't also verify"):
        workflow.verify(session, fill, pharmacist=counter["pharmacist"])

    # A lone pharmacist on a Sunday shift is a real situation, recorded explicitly.
    workflow.verify(session, fill, pharmacist=counter["pharmacist"], allow_self_check=True)
    assert fill.status == FillStatus.READY


def test_stock_cannot_be_handed_over_before_verification(session, counter):
    stock(session, counter, 100)
    fill = queue_fill(session, counter)
    workflow.pull_stock(session, fill, user_id=counter["tech"].id)
    session.commit()

    with pytest.raises(workflow.FillError):
        workflow.hand_over(session, fill)


def test_a_picked_up_fill_is_terminal(session, counter):
    stock(session, counter, 100)
    fill = queue_fill(session, counter)
    workflow.pull_stock(session, fill, user_id=counter["tech"].id)
    workflow.verify(session, fill, pharmacist=counter["pharmacist"])
    workflow.hand_over(session, fill)
    session.commit()

    with pytest.raises(workflow.FillError):
        workflow.pull_stock(session, fill, user_id=counter["tech"].id)


# --- short shelves --------------------------------------------------------


def test_a_short_shelf_produces_a_partial_fill(session, counter):
    stock(session, counter, 12)
    fill = queue_fill(session, counter)

    result = workflow.pull_stock(session, fill, user_id=counter["tech"].id)
    session.commit()

    assert result == {"dispensed": 12, "owed": 18, "status": FillStatus.AWAITING_VERIFICATION, "partial": True}
    assert inventory.on_hand(session, counter["drug"].id, counter["store"].id) == 0


def test_the_balance_owed_becomes_its_own_fill_and_costs_no_refill(session, counter):
    stock(session, counter, 12)
    fill = queue_fill(session, counter)
    workflow.pull_stock(session, fill, user_id=counter["tech"].id)
    session.commit()

    balance = workflow.owed_balance_fill(session, fill, user_id=counter["tech"].id)
    session.commit()

    assert balance.quantity_requested == 18
    assert balance.owed_from_fill_id == fill.id
    assert balance.consumes_refill is False


def test_no_stock_puts_the_fill_on_hold(session, counter):
    fill = queue_fill(session, counter)
    result = workflow.pull_stock(session, fill, user_id=counter["tech"].id)
    session.commit()

    assert result["dispensed"] == 0
    assert fill.status == FillStatus.ON_HOLD
    assert "stock" in fill.hold_reason.lower()


def test_partial_can_be_declined(session, counter):
    stock(session, counter, 12)
    fill = queue_fill(session, counter)

    result = workflow.pull_stock(session, fill, user_id=counter["tech"].id, allow_partial=False)
    session.commit()

    assert result["dispensed"] == 0
    assert fill.status == FillStatus.ON_HOLD
    assert inventory.on_hand(session, counter["drug"].id, counter["store"].id) == 12


# --- refills --------------------------------------------------------------


def test_the_original_fill_does_not_burn_a_refill(session, counter):
    stock(session, counter, 200)
    fill = queue_fill(session, counter)
    workflow.pull_stock(session, fill, user_id=counter["tech"].id)
    session.commit()

    assert counter["script"].refills_remaining == 2
    assert fill.consumes_refill is False


def test_a_script_with_two_refills_allows_exactly_three_fills(session, counter):
    stock(session, counter, 400)
    for _ in range(3):
        fill = queue_fill(session, counter)
        workflow.pull_stock(session, fill, user_id=counter["tech"].id)
        workflow.verify(session, fill, pharmacist=counter["pharmacist"])
        workflow.hand_over(session, fill)
        session.commit()

    assert counter["script"].refills_remaining == 0
    with pytest.raises(workflow.FillError, match="No refills left"):
        queue_fill(session, counter)


def test_queueing_several_at_once_cannot_overdraw_the_script(session, counter):
    """Three fills sitting in the queue must not quietly claim four refills."""
    stock(session, counter, 400)
    queue_fill(session, counter)  # original
    queue_fill(session, counter)  # refill 1
    queue_fill(session, counter)  # refill 2

    with pytest.raises(workflow.FillError, match="No refills left"):
        queue_fill(session, counter)


def test_an_inactive_prescription_is_refused(session, counter):
    counter["script"].is_active = False
    session.add(counter["script"])
    session.commit()

    with pytest.raises(workflow.FillError, match="no longer active"):
        queue_fill(session, counter)


def test_an_expired_prescription_is_refused(session, counter):
    counter["script"].expires_at = today() - timedelta(days=1)
    session.add(counter["script"])
    session.commit()

    with pytest.raises(workflow.FillError, match="expired"):
        queue_fill(session, counter)


# --- cancellation ---------------------------------------------------------


def test_cancelling_returns_units_to_the_lot_they_came_from(session, counter):
    stock(session, counter, 50, expiry_days=100, lot="NEAR")
    stock(session, counter, 50, expiry_days=500, lot="FAR")
    fill = queue_fill(session, counter)
    workflow.pull_stock(session, fill, user_id=counter["tech"].id)
    session.commit()

    # FEFO took from the near-dated lot.
    assert inventory.on_hand(session, counter["drug"].id, counter["store"].id) == 70

    result = workflow.cancel(session, fill, reason="Customer never collected", user_id=counter["tech"].id)
    session.commit()

    assert result["returned_units"] == 30
    assert fill.status == FillStatus.CANCELLED
    assert inventory.on_hand(session, counter["drug"].id, counter["store"].id) == 100

    batches = {b.lot_number: b.quantity_on_hand for b in inventory.pickable_batches(
        session, counter["drug"].id, counter["store"].id
    )}
    assert batches == {"NEAR": 50, "FAR": 50}

    reasons = [t.reason for t in session.exec(select(InventoryTxn)).all()]
    assert TxnReason.RETURN in reasons


def test_cancelling_hands_a_charged_refill_back(session, counter):
    stock(session, counter, 200)
    first = queue_fill(session, counter)
    workflow.pull_stock(session, first, user_id=counter["tech"].id)
    session.commit()

    second = queue_fill(session, counter)
    workflow.pull_stock(session, second, user_id=counter["tech"].id)
    session.commit()
    assert counter["script"].refills_remaining == 1

    workflow.cancel(session, second, reason="Wrong strength", user_id=counter["tech"].id)
    session.commit()
    assert counter["script"].refills_remaining == 2


def test_a_cancelled_fill_is_excluded_from_demand_history(session, counter):
    """A cancelled fill was never demand. Counting it would bias every forecast.

    include_partial_day is on because the fill is pulled now, and the default
    series stops at the last complete day. The subject here is the voided_at
    filter, not the day boundary -- `test_the_series_stops_before_the_day_in_
    progress` in test_forecasting.py covers that.
    """
    from app.ai.forecasting import daily_demand

    def demand() -> float:
        return daily_demand(
            session, counter["drug"].id, store_id=counter["store"].id,
            include_partial_day=True,
        ).sum()

    stock(session, counter, 200)
    fill = queue_fill(session, counter)
    workflow.pull_stock(session, fill, user_id=counter["tech"].id)
    session.commit()
    assert demand() == 30

    workflow.cancel(session, fill, user_id=counter["tech"].id)
    session.commit()

    assert demand() == 0
    # The dispense record survives for the audit trail; it is marked, not deleted.
    events = session.exec(select(DispenseEvent).where(DispenseEvent.fill_id == fill.id)).all()
    assert len(events) == 1 and events[0].voided_at is not None


# --- the queue ------------------------------------------------------------


def test_queue_shows_open_work_and_hides_finished_work(session, counter):
    stock(session, counter, 200)
    open_fill = queue_fill(session, counter)
    done = queue_fill(session, counter)
    workflow.pull_stock(session, done, user_id=counter["tech"].id)
    workflow.verify(session, done, pharmacist=counter["pharmacist"])
    workflow.hand_over(session, done)
    session.commit()

    rows = workflow.queue_view(session, counter["store"].id)
    ids = [row["id"] for row in rows]

    assert open_fill.id in ids
    assert done.id not in ids
    assert rows[0]["drug_name"] == "Testazole"


# --- early-refill detection ----------------------------------------------


def test_early_refill_detection_uses_the_prescriptions_days_supply(session, counter):
    """Not the dispensed quantity. Treating 30 tablets as 30 days assumes one
    a day, which is wrong for anything taken twice daily — and wrong in the
    direction that manufactures flags."""
    from datetime import datetime as dt

    from app.ai.risk import DispenseAnomalyModule

    stock(session, counter, 400)
    counter["script"].days_supply = 30
    session.add(counter["script"])
    session.commit()

    # Two fills eight days apart on a 30-day script: genuinely early.
    for days_ago in (20, 12):
        inventory.dispense(
            session,
            store_id=counter["store"].id,
            drug_id=counter["drug"].id,
            quantity=30,
            customer_id=counter["customer"].id,
            prescription_id=counter["script"].id,
            occurred_at=dt.combine(today() - timedelta(days=days_ago), dt.min.time()),
        )
    session.commit()

    result = DispenseAnomalyModule().run(session, store_id=counter["store"].id)
    flags = result["data"]["early_refills"]

    assert len(flags) == 1
    assert flags[0]["days_between_fills"] == 8
    assert flags[0]["expected_days_supply"] == 30
    assert flags[0]["days_early"] == 22


def test_a_refill_on_schedule_is_not_flagged(session, counter):
    from datetime import datetime as dt

    from app.ai.risk import DispenseAnomalyModule

    stock(session, counter, 400)
    counter["script"].days_supply = 30
    session.add(counter["script"])
    session.commit()

    for days_ago in (40, 8):   # 32 days apart on a 30-day supply
        inventory.dispense(
            session,
            store_id=counter["store"].id,
            drug_id=counter["drug"].id,
            quantity=30,
            customer_id=counter["customer"].id,
            prescription_id=counter["script"].id,
            occurred_at=dt.combine(today() - timedelta(days=days_ago), dt.min.time()),
        )
    session.commit()

    result = DispenseAnomalyModule().run(session, store_id=counter["store"].id)
    assert result["data"]["early_refills"] == []


def test_fills_with_no_prescription_are_skipped_and_counted(session, counter):
    """The honest branch. Without a prescription there is no expected interval,
    and inventing one is what produced six thousand flags against seeded data.
    The skip count is reported so the flag count can be read for what it is."""
    from datetime import datetime as dt

    from app.ai.risk import DispenseAnomalyModule

    stock(session, counter, 400)
    for days_ago in (20, 12):
        inventory.dispense(
            session,
            store_id=counter["store"].id,
            drug_id=counter["drug"].id,
            quantity=30,
            customer_id=counter["customer"].id,
            occurred_at=dt.combine(today() - timedelta(days=days_ago), dt.min.time()),
        )
    session.commit()

    result = DispenseAnomalyModule().run(session, store_id=counter["store"].id)
    coverage = result["data"]["early_refill_coverage"]

    assert result["data"]["early_refills"] == []
    assert coverage["intervals_evaluated"] == 0
    assert coverage["intervals_skipped_no_prescription"] == 1
