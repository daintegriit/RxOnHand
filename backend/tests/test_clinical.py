"""Allergy, adherence and duplicate-therapy checks.

Most of these assert that a check which could not be performed is reported as
such rather than as a check that passed. That distinction is the point of the
module: "we found no conflict" and "we could not tell" look identical in a
result object and mean opposite things at a counter.
"""

from datetime import date, datetime, timedelta

import pytest

from app.ai.clinical import ClinicalChecksModule, proportion_days_covered
from app.models import Customer, Drug, Prescription, Store
from app.services import allergy, inventory

MODULE = ClinicalChecksModule()

PENICILLIN = "Penicillin-class Antibacterial [EPC],Penicillins [CS]"
ACE = "Angiotensin-converting Enzyme Inhibitor [EPC],ACE Inhibitors [MoA]"
NSAID = "Nonsteroidal Anti-inflammatory Drug [EPC]"
STATIN = "HMG-CoA Reductase Inhibitor [EPC]"


# --- allergy matching -----------------------------------------------------


def test_a_stated_allergy_matches_the_drugs_pharmacologic_class():
    """The patient says "penicillin"; the drug record says "Penicillin-class
    Antibacterial [EPC]". Connecting those is the whole job."""
    result = allergy.check("penicillin", "Amoxicillin", PENICILLIN)
    assert len(result.conflicts) == 1
    assert result.conflicts[0].stated == "penicillin"


@pytest.mark.parametrize("stated", ["penicillin", "Penicillin", "PENICILLIN", "penicillins"])
def test_allergy_matching_survives_how_people_actually_type(stated):
    assert allergy.check(stated, "Amoxicillin", PENICILLIN).conflicts


def test_an_unrelated_drug_does_not_conflict():
    result = allergy.check("penicillin", "Lisinopril", ACE)
    assert not result.conflicts
    assert result.is_clear


def test_an_uninterpretable_allergy_is_not_reported_as_clear():
    """The failure this module exists to prevent. "No conflict found" when the
    allergy text was never understood converts a gap in the data into a clean
    bill of health."""
    result = allergy.check("that pink stuff", "Amoxicillin", PENICILLIN)
    assert not result.conflicts
    assert result.unevaluated == ["that pink stuff"]
    assert result.is_clear is False


def test_a_drug_with_no_class_data_cannot_be_cleared():
    """Same principle from the other side: a known allergy against a drug we
    know nothing about is unevaluated, not safe."""
    result = allergy.check("penicillin", "Mystery Drug", "")
    assert result.is_clear is False
    assert result.unevaluated == ["penicillin"]


def test_non_drug_allergies_are_not_counted_as_unevaluated():
    """Latex is a real allergy with no pharmacologic class. Listing it as
    'could not evaluate' would bury the genuine gaps in noise."""
    result = allergy.check("latex, penicillin", "Amoxicillin", PENICILLIN)
    assert [c.stated for c in result.conflicts] == ["penicillin"]
    assert result.unevaluated == []


def test_multiple_allergies_are_each_evaluated():
    result = allergy.check("sulfa, penicillin, latex", "Amoxicillin", PENICILLIN)
    assert len(result.conflicts) == 1
    assert "sulfa" in result.checked


def test_a_record_holding_only_a_non_drug_allergy_is_clear():
    """Latex was recognised and set aside, so the check ran to completion.

    Reporting this as unverified was the first version's behaviour, and it is
    wrong in a way that matters: a fifth of patient records carry latex, and
    no amount of pharmacist work could ever clear the badge, because there is
    nothing to resolve. An unverified state that cannot be resolved trains
    people to ignore the one that can.
    """
    result = allergy.check("latex", "Amoxicillin", PENICILLIN)
    assert result.state == "clear"
    assert result.is_clear
    assert result.set_aside == ["latex"]


def test_a_partly_interpretable_record_is_not_clear():
    """Half the record parsed and nothing collided. That is not clear.

    This passed in the first version, because is_clear asked only whether
    something had been checked -- not whether everything had. One
    uninterpreted term is enough to withhold the verdict.
    """
    result = allergy.check("penicillin, that pink stuff", "Lisinopril", ACE)
    assert not result.conflicts
    assert result.checked == ["penicillin"]
    assert result.unevaluated == ["that pink stuff"]
    assert result.is_clear is False
    assert result.state == "unknown"


def test_no_allergies_on_file_is_its_own_state():
    """Distinct from "unknown", because it is a different person's job.

    Unknown means a pharmacist has to read text the matcher couldn't. Nothing
    on file means nobody has asked the patient. Most records carry no allergy
    text, so folding this into unknown greys out most of the queue.
    """
    for empty in (None, "", "   "):
        result = allergy.check(empty, "Amoxicillin", PENICILLIN)
        assert result.state == "none_on_file"
        assert result.is_clear is False
        assert result.unevaluated == []


def test_an_explicit_denial_of_allergies_reads_as_clear():
    """"NKDA" is an answer, not a blank. Someone asked and recorded it."""
    for stated in ("NKDA", "nka", "no known drug allergies", "none"):
        result = allergy.check(stated, "Amoxicillin", PENICILLIN)
        assert result.state == "clear", stated




# --- adherence ------------------------------------------------------------


TODAY = date(2026, 12, 9)


def ago(days: int) -> date:
    return TODAY - timedelta(days=days)


def test_continuous_supply_scores_as_adherent():
    pdc = proportion_days_covered([(ago(89), 30), (ago(59), 30), (ago(29), 30)], 180, TODAY)
    assert pdc == 1.0


def test_gaps_between_fills_lower_the_score():
    pdc = proportion_days_covered([(ago(90), 30), (ago(45), 30), (ago(0), 30)], 180, TODAY)
    assert pdc is not None and pdc < 0.80


def test_overlapping_early_refills_do_not_inflate_the_score():
    """PDC measures days covered, not days dispensed. Collecting early must
    not look like better adherence than collecting on time."""
    pdc = proportion_days_covered([(ago(60), 30), (ago(45), 30), (ago(30), 30)], 180, TODAY)
    assert pdc is not None and pdc <= 1.0


def test_a_single_fill_gets_no_verdict():
    """One fill is a new prescription, not evidence of anything."""
    assert proportion_days_covered([(ago(30), 30)], 180, TODAY) is None


def test_missing_days_supply_yields_no_verdict_rather_than_zero():
    """Returning 0.0 would report perfect non-adherence on the strength of a
    field nobody filled in."""
    assert proportion_days_covered([(ago(60), 0), (ago(30), 0)], 180, TODAY) is None
    assert proportion_days_covered([(ago(60), 0), (ago(30), 30)], 180, TODAY) is None


# --- the module end to end ------------------------------------------------


@pytest.fixture
def patient(session):
    store = Store(name="RxPulse Newark", street="1 Main St", city="Newark", state="NJ",
                  postal_code="07102", latitude=40.74, longitude=-74.18)
    amox = Drug(ndc_code="0093-4155", name="Amoxicillin", generic_name="amoxicillin",
                form="tablet", strength="875 mg", pharm_classes=PENICILLIN,
                unit_cost=0.14, unit_price=0.62)
    lisin = Drug(ndc_code="0093-1000", name="Lisinopril", generic_name="lisinopril",
                 form="tablet", strength="10 mg", pharm_classes=ACE,
                 unit_cost=0.06, unit_price=0.35)
    enal = Drug(ndc_code="0093-1001", name="Enalapril", generic_name="enalapril",
                form="tablet", strength="5 mg", pharm_classes=ACE,
                unit_cost=0.07, unit_price=0.38)
    customer = Customer(first_name="Ana", last_name="Duarte",
                        date_of_birth=date(1970, 4, 2), allergies="penicillin")
    session.add_all([store, amox, lisin, enal, customer])
    session.commit()
    for o in (store, amox, lisin, enal, customer):
        session.refresh(o)
    return {"store": store, "amox": amox, "lisin": lisin, "enal": enal, "customer": customer}


def test_a_pending_fill_that_conflicts_is_reported(session, patient):
    result = MODULE.run(session, customer_id=patient["customer"].id, drug_id=patient["amox"].id)
    conflicts = result["data"]["allergy"]["conflicts"]
    assert len(conflicts) == 1
    assert conflicts[0]["drug_name"] == "Amoxicillin"
    assert result["data"]["allergy"]["clear"] is False


def test_a_pending_fill_that_does_not_conflict_is_cleared(session, patient):
    result = MODULE.run(session, customer_id=patient["customer"].id, drug_id=patient["lisin"].id)
    assert result["data"]["allergy"]["conflicts"] == []
    assert result["data"]["allergy"]["clear"] is True


def test_the_queue_badge_and_the_clinical_panel_cannot_disagree(session, patient):
    """Both read one rule off AllergyCheck instead of each restating it.

    They were two statements of one sentence and they drifted: the panel
    required that nothing be left uninterpreted, the queue badge did not. The
    lenient one was the badge -- the only one a pharmacist sees without
    clicking through.
    """
    customer, drug = patient["customer"], patient["amox"]
    customer.allergies = "penicillin, that pink stuff"
    session.add(customer)
    session.commit()

    panel = MODULE.run(session, customer_id=customer.id, drug_id=drug.id)
    direct = allergy.check(customer.allergies, drug.name, drug.pharm_classes)

    # A conflict outranks the uninterpreted term; both must say so.
    assert panel["data"]["allergy"]["state"] == direct.state == "conflict"
    assert panel["data"]["allergy"]["clear"] is direct.is_clear is False


def test_a_patient_with_no_allergies_recorded_is_not_cleared(session, patient):
    """An empty allergy field is an unasked question, not an answer."""
    customer = patient["customer"]
    customer.allergies = ""
    session.add(customer)
    session.commit()

    result = MODULE.run(session, customer_id=customer.id, drug_id=patient["lisin"].id)
    assert result["data"]["allergy"]["state"] == "none_on_file"
    assert result["data"]["allergy"]["clear"] is False
    assert result["data"]["allergy"]["on_file"] is False


def test_every_result_states_that_interactions_were_not_checked(session, patient):
    """Non-negotiable. A pharmacist who believes the system checks interactions
    may stop checking them, and it does not check them."""
    result = MODULE.run(session, customer_id=patient["customer"].id, drug_id=patient["lisin"].id)
    assert result["data"]["interactions_checked"] is False
    assert any("interaction" in note.lower() for note in result["notes"])


def test_duplicate_therapy_in_one_class_is_reported(session, patient):
    for drug in (patient["lisin"], patient["enal"]):
        session.add(Prescription(
            customer_id=patient["customer"].id, drug_id=drug.id,
            prescriber_name="Dr. Brenner", quantity_per_fill=30, days_supply=30,
        ))
    session.commit()

    result = MODULE.run(session, customer_id=patient["customer"].id)
    duplicates = result["data"]["duplicate_therapy"]
    assert len(duplicates) == 1
    assert set(duplicates[0]["drug_names"]) == {"Lisinopril", "Enalapril"}


def test_drugs_in_different_classes_are_not_duplicates(session, patient):
    for drug in (patient["lisin"], patient["amox"]):
        session.add(Prescription(
            customer_id=patient["customer"].id, drug_id=drug.id,
            prescriber_name="Dr. Brenner", quantity_per_fill=30, days_supply=30,
        ))
    session.commit()
    assert MODULE.run(session, customer_id=patient["customer"].id)["data"]["duplicate_therapy"] == []


def test_adherence_is_scored_from_real_fills(session, patient):
    script = Prescription(
        customer_id=patient["customer"].id, drug_id=patient["lisin"].id,
        prescriber_name="Dr. Brenner", quantity_per_fill=30, days_supply=30,
    )
    session.add(script)
    session.commit()
    session.refresh(script)

    inventory.receive_stock(
        session, store_id=patient["store"].id, drug_id=patient["lisin"].id,
        lot_number="A", quantity=500, expiry_date=date.today() + timedelta(days=400),
    )
    session.commit()
    for days_ago in (89, 59, 29):
        inventory.dispense(
            session, store_id=patient["store"].id, drug_id=patient["lisin"].id,
            quantity=30, customer_id=patient["customer"].id, prescription_id=script.id,
            occurred_at=datetime.combine(date.today() - timedelta(days=days_ago), datetime.min.time()),
        )
    session.commit()

    rows = MODULE.run(session, customer_id=patient["customer"].id)["data"]["adherence"]
    row = next(r for r in rows if r["prescription_id"] == script.id)
    assert row["fills"] == 3
    assert row["proportion_days_covered"] is not None
    assert row["adherent"] is True


def test_an_unknown_customer_is_an_error_not_an_empty_result(session):
    with pytest.raises(ValueError, match="No customer"):
        MODULE.run(session, customer_id=9999)
