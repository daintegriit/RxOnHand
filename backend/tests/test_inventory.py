from datetime import date, timedelta

import pytest

from sqlmodel import select

from app.models import Drug, InventoryTxn, Store, StorePrice, TxnReason
from app.services import inventory


def make_store(session, name="Main", lat=40.6862, lon=-73.3737) -> Store:
    store = Store(
        name=name, street="1 Test St", city="Lindenhurst", state="NY",
        postal_code="11757", latitude=lat, longitude=lon,
    )
    session.add(store)
    session.commit()
    session.refresh(store)
    return store


def make_drug(session, ndc="11111-111-11") -> Drug:
    drug = Drug(
        ndc_code=ndc, name="Testazole", generic_name="testazole", form="tablet",
        strength="10 mg", unit_cost=0.5, unit_price=2.0,
    )
    session.add(drug)
    session.commit()
    session.refresh(drug)
    return drug


def test_dispense_picks_the_lot_that_expires_first(session):
    store, drug = make_store(session), make_drug(session)
    later = inventory.receive_stock(
        session, store_id=store.id, drug_id=drug.id, lot_number="LATE", quantity=100,
        expiry_date=date.today() + timedelta(days=400),
    )
    sooner = inventory.receive_stock(
        session, store_id=store.id, drug_id=drug.id, lot_number="SOON", quantity=40,
        expiry_date=date.today() + timedelta(days=20),
    )
    session.commit()

    events = inventory.dispense(session, store_id=store.id, drug_id=drug.id, quantity=30)
    session.commit()

    assert len(events) == 1
    assert events[0].batch_id == sooner.id
    assert sooner.quantity_on_hand == 10
    assert later.quantity_on_hand == 100


def test_dispense_splits_across_lots_when_one_is_short(session):
    store, drug = make_store(session), make_drug(session)
    for lot, days in (("A", 30), ("B", 60)):
        inventory.receive_stock(
            session, store_id=store.id, drug_id=drug.id, lot_number=lot, quantity=25,
            expiry_date=date.today() + timedelta(days=days),
        )
    session.commit()

    events = inventory.dispense(session, store_id=store.id, drug_id=drug.id, quantity=40)
    session.commit()

    assert sorted(e.quantity for e in events) == [15, 25]
    assert inventory.on_hand(session, drug.id, store.id) == 10


def test_stock_does_not_leak_between_stores(session):
    """The whole point of store scoping: Babylon's shelf is not Bay Shore's shelf."""
    babylon, bay_shore = make_store(session, "Babylon"), make_store(session, "Bay Shore")
    drug = make_drug(session)
    inventory.receive_stock(
        session, store_id=babylon.id, drug_id=drug.id, lot_number="A", quantity=100,
        expiry_date=date.today() + timedelta(days=200),
    )
    session.commit()

    assert inventory.on_hand(session, drug.id, babylon.id) == 100
    assert inventory.on_hand(session, drug.id, bay_shore.id) == 0
    with pytest.raises(inventory.InsufficientStock):
        inventory.dispense(session, store_id=bay_shore.id, drug_id=drug.id, quantity=1)

    by_store = inventory.on_hand_by_store(session, drug.id)
    assert by_store == {babylon.id: 100}


def test_dispense_refuses_to_go_negative(session):
    store, drug = make_store(session), make_drug(session)
    inventory.receive_stock(
        session, store_id=store.id, drug_id=drug.id, lot_number="A", quantity=5,
        expiry_date=date.today() + timedelta(days=90),
    )
    session.commit()

    with pytest.raises(inventory.InsufficientStock):
        inventory.dispense(session, store_id=store.id, drug_id=drug.id, quantity=6)


def test_expired_lots_are_never_picked_or_counted(session):
    store, drug = make_store(session), make_drug(session)
    inventory.receive_stock(
        session, store_id=store.id, drug_id=drug.id, lot_number="DEAD", quantity=50,
        expiry_date=date.today() - timedelta(days=1),
    )
    session.commit()

    assert inventory.on_hand(session, drug.id, store.id) == 0
    with pytest.raises(inventory.InsufficientStock):
        inventory.dispense(session, store_id=store.id, drug_id=drug.id, quantity=1)


def test_quarantined_lots_are_excluded(session):
    """A recall marks the lot; it must stop being sellable immediately."""
    store, drug = make_store(session), make_drug(session)
    batch = inventory.receive_stock(
        session, store_id=store.id, drug_id=drug.id, lot_number="RECALLED", quantity=80,
        expiry_date=date.today() + timedelta(days=300),
    )
    session.commit()
    batch.quarantined = True
    session.add(batch)
    session.commit()

    assert inventory.on_hand(session, drug.id, store.id) == 0


def test_ledger_balances_against_on_hand(session):
    store, drug = make_store(session), make_drug(session)
    inventory.receive_stock(
        session, store_id=store.id, drug_id=drug.id, lot_number="A", quantity=100,
        expiry_date=date.today() + timedelta(days=200),
    )
    session.commit()
    inventory.dispense(session, store_id=store.id, drug_id=drug.id, quantity=30)
    inventory.dispense(session, store_id=store.id, drug_id=drug.id, quantity=12)
    session.commit()

    ledger_total = sum(t.qty_delta for t in session.exec(select(InventoryTxn)).all())
    assert ledger_total == inventory.on_hand(session, drug.id, store.id) == 58


def test_write_off_expired_records_the_loss(session):
    store, drug = make_store(session), make_drug(session)
    inventory.receive_stock(
        session, store_id=store.id, drug_id=drug.id, lot_number="OLD", quantity=20,
        expiry_date=date.today() - timedelta(days=3), unit_cost=0.5,
    )
    session.commit()

    written = inventory.write_off_expired(session)
    session.commit()

    assert written[0]["units"] == 20
    assert written[0]["cost"] == 10.0
    reasons = [t.reason for t in session.exec(select(InventoryTxn)).all()]
    assert TxnReason.WASTE_EXPIRED in reasons


def test_store_price_overrides_the_catalog_price(session):
    store, drug = make_store(session), make_drug(session)
    assert inventory.price_for(session, drug.id, store.id) == 2.0

    session.add(StorePrice(store_id=store.id, drug_id=drug.id, unit_price=2.35))
    session.commit()
    assert inventory.price_for(session, drug.id, store.id) == 2.35
