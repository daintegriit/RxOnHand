"""Recall matching end to end, against a static feed.

The split these tests defend: a confident match pulls stock, an unconfident one
asks a human. Collapsing the two in either direction is the failure — either
recalled product stays sellable, or good product gets pulled on a guess.
"""

from datetime import date, datetime, timedelta

import pytest
from sqlmodel import select

from app.ai.recall import RecallMatchModule, StaticRecallSource
from app.models import Alert, AlertKind, Batch, Customer, Drug, Recall, Severity, Store
from app.services import inventory

MODULE = RecallMatchModule()


@pytest.fixture
def shelf(session):
    store = Store(
        name="Clifton", street="1105 Main Ave", city="Clifton", state="NJ",
        postal_code="07011", latitude=40.8584, longitude=-74.1638,
    )
    session.add(store)
    session.commit()
    session.refresh(store)

    drug = Drug(
        ndc_code="50090-100-01", name="Lisinopril", generic_name="lisinopril",
        form="tablet", strength="10 mg", unit_cost=0.06, unit_price=0.35,
    )
    other = Drug(
        ndc_code="50099-999-01", name="Unrelatazole", generic_name="unrelatazole",
        form="tablet", strength="5 mg", unit_cost=0.1, unit_price=0.5,
    )
    customer = Customer(first_name="Ana", last_name="Duarte", date_of_birth=date(1970, 4, 2))
    session.add_all([drug, other, customer])
    session.commit()
    for o in (drug, other, customer):
        session.refresh(o)

    for lot in ("LIS2512789", "LIS2601456"):
        inventory.receive_stock(
            session, store_id=store.id, drug_id=drug.id, lot_number=lot,
            quantity=200, expiry_date=date.today() + timedelta(days=400), unit_cost=0.06,
        )
    inventory.receive_stock(
        session, store_id=store.id, drug_id=other.id, lot_number="UNR2501111",
        quantity=100, expiry_date=date.today() + timedelta(days=400), unit_cost=0.1,
    )
    session.commit()
    return {"store": store, "drug": drug, "other": other, "customer": customer}


def record(**overrides) -> dict:
    base = {
        "recall_number": "D-1234-2026",
        "classification": "Class I",
        "status": "Ongoing",
        "recalling_firm": "Meridian Labs",
        "product_description": "Lisinopril tablets 10 mg",
        "reason_for_recall": "Subpotent product",
        "code_info": "Lot #: LIS2512789; Exp: 01/2028",
        "report_date": "20261201",
        "openfda": {"product_ndc": ["50090-100"]},
    }
    base.update(overrides)
    return base


def run(session, records, **kwargs):
    return MODULE.run(session, source=StaticRecallSource(records), **kwargs)


# --- confident matches quarantine ----------------------------------------


def test_an_exact_lot_match_quarantines_that_lot_only(session, shelf):
    result = run(session, [record()])
    session.commit()

    assert result["data"]["batches_quarantined"] == 1
    hit = result["data"]["quarantined"][0]
    assert hit["lot_number"] == "LIS2512789"
    assert hit["matched_on"] == "lot code"

    batches = {b.lot_number: b for b in session.exec(select(Batch)).all()}
    assert batches["LIS2512789"].quarantined
    assert "D-1234-2026" in batches["LIS2512789"].quarantine_reason
    assert not batches["LIS2601456"].quarantined   # the other lot is untouched


def test_quarantined_stock_stops_being_sellable(session, shelf):
    """The flag has to mean something downstream, or it is decoration."""
    before = inventory.on_hand(session, shelf["drug"].id, shelf["store"].id)
    assert before == 400

    run(session, [record()])
    session.commit()

    assert inventory.on_hand(session, shelf["drug"].id, shelf["store"].id) == 200
    with pytest.raises(inventory.InsufficientStock):
        inventory.dispense(
            session, store_id=shelf["store"].id, drug_id=shelf["drug"].id, quantity=400
        )


def test_all_lots_phrasing_quarantines_every_lot_of_that_product(session, shelf):
    result = run(session, [record(code_info="All lots within expiry")])
    session.commit()

    assert result["data"]["batches_quarantined"] == 2
    assert {q["matched_on"] for q in result["data"]["quarantined"]} == {"all lots"}
    assert inventory.on_hand(session, shelf["drug"].id, shelf["store"].id) == 0


def test_a_different_product_is_left_alone(session, shelf):
    run(session, [record()])
    session.commit()
    assert inventory.on_hand(session, shelf["other"].id, shelf["store"].id) == 100


def test_lot_codes_match_across_punctuation_and_case(session, shelf):
    result = run(session, [record(code_info="lot lis-2512789")])
    session.commit()
    assert result["data"]["batches_quarantined"] == 1


# --- unconfident matches do NOT touch stock ------------------------------


def test_an_unreadable_notice_flags_for_review_without_pulling_stock(session, shelf):
    """The honest branch. The product matches, the lot codes don't resolve,
    so a pharmacist reads the notice rather than the system guessing."""
    result = run(session, [record(code_info="See enclosed correspondence")])
    session.commit()

    assert result["data"]["batches_quarantined"] == 0
    assert len(result["data"]["needs_review"]) == 1
    assert "No lot codes" in result["data"]["needs_review"][0]["reason"]

    assert inventory.on_hand(session, shelf["drug"].id, shelf["store"].id) == 400
    alerts = session.exec(select(Alert).where(Alert.kind == AlertKind.RECALL)).all()
    assert len(alerts) == 1
    assert "Check by hand" in alerts[0].title


def test_a_notice_naming_lots_we_do_not_hold_pulls_nothing(session, shelf):
    result = run(session, [record(code_info="Lot #: SOMEONE-ELSES-9999")])
    session.commit()

    assert result["data"]["batches_quarantined"] == 0
    assert "none of which are on our shelves" in result["data"]["needs_review"][0]["reason"]
    assert inventory.on_hand(session, shelf["drug"].id, shelf["store"].id) == 400


def test_dry_run_reports_without_acting(session, shelf):
    result = run(session, [record()], apply=False)
    session.commit()

    assert result["data"]["batches_quarantined"] == 1
    assert result["data"]["applied"] is False
    assert inventory.on_hand(session, shelf["drug"].id, shelf["store"].id) == 400
    assert any("Dry run" in n for n in result["notes"])


# --- alerts and bookkeeping ----------------------------------------------


def test_class_one_is_critical_and_class_two_is_not(session, shelf):
    run(session, [record()])
    session.commit()
    alert = session.exec(select(Alert).where(Alert.kind == AlertKind.RECALL)).first()
    assert alert.severity == Severity.CRITICAL

    for a in session.exec(select(Alert)).all():
        session.delete(a)
    for b in session.exec(select(Batch)).all():
        b.quarantined = False
    session.commit()

    run(session, [record(recall_number="D-9999-2026", classification="Class III")])
    session.commit()
    alert = session.exec(select(Alert).where(Alert.kind == AlertKind.RECALL)).first()
    assert alert.severity == Severity.WARNING


def test_the_recall_is_recorded_even_when_nothing_matched(session, shelf):
    """'We checked and it didn't affect us' is an answer worth keeping."""
    run(session, [record(openfda={"product_ndc": ["99999-999"]})])
    session.commit()

    stored = session.exec(select(Recall)).all()
    assert len(stored) == 1
    assert stored[0].recall_number == "D-1234-2026"


def test_rechecking_the_same_recall_does_not_duplicate_anything(session, shelf):
    for _ in range(3):
        run(session, [record()])
        session.commit()

    assert len(session.exec(select(Recall)).all()) == 1
    assert len(session.exec(select(Alert).where(Alert.kind == AlertKind.RECALL)).all()) == 1


def test_customers_who_received_the_recalled_lot_are_listed(session, shelf):
    """A recall is not only about what is still on the shelf."""
    inventory.dispense(
        session, store_id=shelf["store"].id, drug_id=shelf["drug"].id,
        quantity=30, customer_id=shelf["customer"].id,
    )
    session.commit()

    result = run(session, [record()])
    session.commit()

    affected = result["data"]["quarantined"][0]["customers_affected"]
    assert len(affected) == 1
    assert affected[0]["customer_id"] == shelf["customer"].id
    assert affected[0]["units"] == 30


def test_an_empty_feed_is_not_an_error(session, shelf):
    result = run(session, [])
    assert result["data"]["records_checked"] == 0
    assert result["data"]["batches_quarantined"] == 0
