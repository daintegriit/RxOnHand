"""Module 7 - the deterministic half of clinical checking.

Three things that can be computed and audited:

  Allergy        a stated allergy against the drug's pharmacologic class
  Adherence      proportion of days covered, from fill dates and days supply
  Duplicate      two active prescriptions in the same pharmacologic class

And one that is deliberately absent: **drug-drug interaction severity.**

That is not an oversight and not a scheduling decision. Interaction severity
needs a maintained clinical source — DrugBank, Lexicomp, First Databank or
similar — and an unvetted interaction checker is worse than none at all,
because staff will trust it. A pharmacist who knows the system does not check
interactions still checks them. A pharmacist told it does, and shown a clean
result built from an incomplete source, may not. The module reports plainly
that interactions were not examined, on every single result.

The same principle runs through the parts that are implemented: a check that
could not be performed is never reported as a check that passed.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlmodel import Session, select

from app.ai.base import AIModule, ModuleResult, ModuleStatus, register
from app.models import Customer, DispenseEvent, Drug, Prescription, today
from app.services import allergy

# Proportion of Days Covered. 0.80 is the conventional threshold across
# quality measures; below it a patient is considered non-adherent.
ADHERENCE_THRESHOLD = 0.80
ADHERENCE_WINDOW_DAYS = 180
MIN_FILLS_FOR_ADHERENCE = 2

# Classes to compare on for duplicate therapy. EPC is the established
# pharmacologic class; the chemical-structure and mechanism classes are too
# broad and would flag every pair of tablets.
DUPLICATE_CLASS_SUFFIX = "[epc]"


def _epc_classes(drug: Drug) -> set[str]:
    return {
        c.strip().lower()
        for c in (drug.pharm_classes or "").split(",")
        if c.strip().lower().endswith(DUPLICATE_CLASS_SUFFIX)
    }


def proportion_days_covered(
    fills: list[tuple[date, int]], window_days: int, as_of: date
) -> float | None:
    """PDC over the window: the share of days the patient held medication.

    Takes (dispense date, days supply) pairs. Overlapping supplies are counted
    once — the measure is days covered, not days dispensed, so an early refill
    does not inflate it.
    """
    if len(fills) < MIN_FILLS_FOR_ADHERENCE:
        return None

    # A fill with no recorded days supply cannot contribute coverage, and if
    # none of them have one there is nothing to measure. Returning 0.0 there
    # would report perfect non-adherence on the strength of missing data.
    usable = [(d, n) for d, n in fills if n > 0]
    if len(usable) < MIN_FILLS_FOR_ADHERENCE:
        return None

    window_start = as_of - timedelta(days=window_days)
    covered: set[date] = set()
    for dispensed_on, days_supply in usable:
        for offset in range(days_supply):
            day = dispensed_on + timedelta(days=offset)
            if window_start <= day <= as_of:
                covered.add(day)

    first_fill = max(min(f[0] for f in usable), window_start)
    denominator = (as_of - first_fill).days + 1
    if denominator <= 0:
        return None
    return round(len(covered) / denominator, 3)


class ClinicalChecksModule(AIModule):
    key = "clinical_checks"
    name = "Allergy, adherence and duplicate therapy"
    description = (
        "Checks a fill against the customer's stated allergies by pharmacologic "
        "class, scores refill adherence, and flags duplicate therapy. Does not "
        "check drug-drug interactions."
    )
    status = ModuleStatus.IMPLEMENTED
    requires = [
        "pharmacologic classes on drug records (imported from openFDA)",
        "a licensed clinical source before interaction severity can be added",
    ]

    def run(self, session: Session, **kwargs: Any) -> ModuleResult:
        customer_id: int | None = kwargs.get("customer_id")
        drug_id: int | None = kwargs.get("drug_id")
        as_of: date = kwargs.get("as_of") or today()

        if customer_id is None:
            raise ValueError("customer_id is required.")
        customer = session.get(Customer, customer_id)
        if customer is None:
            raise ValueError(f"No customer {customer_id}.")

        pending = session.get(Drug, drug_id) if drug_id else None
        if drug_id and pending is None:
            raise ValueError(f"No drug {drug_id}.")

        allergy_result = self._allergies(session, customer, pending)
        adherence = self._adherence(session, customer_id, as_of)
        duplicates = self._duplicate_therapy(session, customer_id)

        notes = [
            "Drug-drug interactions are NOT checked. That needs a maintained "
            "clinical source, and an interaction checker built on an unvetted "
            "one is worse than none because staff will rely on it.",
            "Allergy matching covers common terms against the pharmacologic "
            "classes openFDA publishes. Anything it could not interpret is "
            "listed as unevaluated rather than counted as clear.",
        ]

        unevaluated = allergy_result.get("unevaluated") or []
        confidence = "low" if unevaluated else "medium"

        return ModuleResult(
            module=self.key,
            generated_at=datetime.now(UTC).isoformat(),
            confidence=confidence,
            notes=notes,
            data={
                "customer_id": customer_id,
                "as_of": as_of.isoformat(),
                "interactions_checked": False,
                "allergy": allergy_result,
                "adherence": adherence,
                "duplicate_therapy": duplicates,
            },
        )

    # --- allergies --------------------------------------------------------

    def _allergies(self, session: Session, customer: Customer, pending: Drug | None) -> dict:
        """Check the pending fill, or every drug the customer is on."""
        targets = [pending] if pending else self._active_drugs(session, customer.id)
        if not targets:
            # Every key the populated branch returns, so a consumer never has
            # to tell "false" apart from "the key wasn't there".
            return {
                "evaluated_against": [],
                "conflicts": [],
                "unevaluated": allergy.split_allergies(customer.allergies),
                "checked": [],
                "set_aside": [],
                "on_file": bool(allergy.split_allergies(customer.allergies)),
                "clear": False,
                "state": "unknown",
                "reason": "No drug to check against.",
            }

        conflicts, unevaluated, checked, set_aside = [], set(), set(), set()
        on_file = False
        for drug in targets:
            result = allergy.check(customer.allergies, drug.name, drug.pharm_classes)
            for finding in result.conflicts:
                conflicts.append(
                    {
                        "drug_id": drug.id,
                        "drug_name": drug.name,
                        "stated_allergy": finding.stated,
                        "matched_class": finding.matched_class,
                    }
                )
            unevaluated.update(result.unevaluated)
            checked.update(result.checked)
            set_aside.update(result.set_aside)
            on_file = on_file or result.on_file

        return {
            "evaluated_against": [d.name for d in targets],
            "conflicts": conflicts,
            "unevaluated": sorted(unevaluated),
            "checked": sorted(checked),
            # Recognised terms with no pharmacologic class to collide with
            # (latex, shellfish), and the phrases meaning "asked, none".
            # Named rather than dropped so nobody reads silence as a match.
            "set_aside": sorted(set_aside),
            "on_file": on_file,
            # One rule, defined on AllergyCheck. Restating it here is how the
            # queue and this panel came to disagree about the same fill.
            "clear": not conflicts and not unevaluated and bool(checked or set_aside),
            "state": (
                "conflict" if conflicts
                else "none_on_file" if not on_file
                else "clear" if not unevaluated and (checked or set_aside)
                else "unknown"
            ),
        }

    def _active_drugs(self, session: Session, customer_id: int) -> list[Drug]:
        scripts = session.exec(
            select(Prescription).where(
                Prescription.customer_id == customer_id,
                Prescription.is_active == True,  # noqa: E712
            )
        ).all()
        drugs = {}
        for script in scripts:
            drug = session.get(Drug, script.drug_id)
            if drug:
                drugs[drug.id] = drug
        return list(drugs.values())

    # --- adherence --------------------------------------------------------

    def _adherence(self, session: Session, customer_id: int, as_of: date) -> list[dict]:
        scripts = session.exec(
            select(Prescription).where(
                Prescription.customer_id == customer_id,
                Prescription.is_active == True,  # noqa: E712
            )
        ).all()

        rows = []
        for script in scripts:
            events = session.exec(
                select(DispenseEvent).where(
                    DispenseEvent.prescription_id == script.id,
                    DispenseEvent.voided_at.is_(None),
                )
            ).all()
            fills = [(e.dispensed_at.date(), script.days_supply) for e in events]
            pdc = proportion_days_covered(fills, ADHERENCE_WINDOW_DAYS, as_of)
            drug = session.get(Drug, script.drug_id)

            rows.append(
                {
                    "prescription_id": script.id,
                    "drug_id": script.drug_id,
                    "drug_name": drug.name if drug else str(script.drug_id),
                    "fills": len(fills),
                    "days_supply": script.days_supply,
                    "proportion_days_covered": pdc,
                    "adherent": None if pdc is None else pdc >= ADHERENCE_THRESHOLD,
                    # Fewer than two fills is not evidence of non-adherence —
                    # it is a new prescription, and scoring it would be a
                    # verdict on no data.
                    "reason": (
                        None if pdc is not None
                        else "Too few fills with a recorded days supply to measure."
                    ),
                }
            )
        return rows

    # --- duplicate therapy ------------------------------------------------

    def _duplicate_therapy(self, session: Session, customer_id: int) -> list[dict]:
        """Two active prescriptions in the same established pharmacologic class.

        Often legitimate — a short course alongside a maintenance drug, or a
        deliberate taper — so this reports rather than warns.
        """
        drugs = self._active_drugs(session, customer_id)
        findings = []
        for i, first in enumerate(drugs):
            for second in drugs[i + 1:]:
                shared = _epc_classes(first) & _epc_classes(second)
                if shared:
                    findings.append(
                        {
                            "drug_ids": [first.id, second.id],
                            "drug_names": [first.name, second.name],
                            "shared_classes": sorted(shared),
                            "note": "May be intentional. Reported, not flagged.",
                        }
                    )
        return findings


clinical_module = register(ClinicalChecksModule())
