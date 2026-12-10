"""Alert writing. Exists because a signature mismatch here fails silently in the UI."""

from datetime import date, timedelta

from sqlmodel import select

from app.ai import MODULES
from app.models import Alert, AlertKind, Drug, Severity, Store, today
from app.services import inventory
from app.services.alerts import upsert_alert


def make_store(session, name="Lindenhurst") -> Store:
    store = Store(
        name=name, street="1 Wellwood Ave", city="Lindenhurst", state="NY",
        postal_code="11757", latitude=40.6862, longitude=-73.3737,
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


def test_upsert_alert_accepts_every_field_its_callers_pass(session):
    """Pins the full keyword surface. The modules call this with all of them."""
    store, drug = make_store(session), make_drug(session)
    alert = upsert_alert(
        session,
        kind=AlertKind.EXPIRY_RISK,
        severity=Severity.CRITICAL,
        title="Test",
        detail="detail",
        payload={"a": 1},
        store_id=store.id,
        drug_id=drug.id,
        batch_id=None,
        customer_id=None,
        dedupe_key="test:1",
        source_module="expiry_risk",
    )
    session.commit()
    assert alert.store_id == store.id
    assert alert.drug_id == drug.id


def test_the_same_finding_twice_updates_rather_than_duplicates(session):
    store = make_store(session)
    for title in ("First look", "Second look"):
        upsert_alert(
            session, kind=AlertKind.EXPIRY_RISK, title=title,
            dedupe_key="expiry:1", store_id=store.id,
        )
        session.commit()

    alerts = session.exec(select(Alert)).all()
    assert len(alerts) == 1
    assert alerts[0].title == "Second look"


def test_expiry_module_writes_an_alert_end_to_end(session):
    """The path the 'Run checks now' button takes."""
    store, drug = make_store(session), make_drug(session)
    inventory.receive_stock(
        session, store_id=store.id, drug_id=drug.id, lot_number="SHORT", quantity=40,
        expiry_date=today() + timedelta(days=20), unit_cost=0.5,
    )
    session.commit()

    result = MODULES["expiry_risk"].run(session, emit_alerts=True)
    session.commit()

    assert result["data"]["lots_at_risk"] == 1
    written = session.exec(select(Alert)).all()
    assert len(written) == 1
    assert written[0].store_id == store.id
    assert written[0].kind == AlertKind.EXPIRY_RISK
