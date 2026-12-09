"""Module 4 - interaction, allergy, and adherence checks.

Scaffolded, not implemented, and the reason matters: a clinical interaction
checker built on an unvetted data source is worse than no checker, because staff
will trust it. This module stays disabled until it is backed by a licensed or
authoritative source (RxNorm + DrugBank or an equivalent), and even then it
returns evidence with a source citation per finding rather than a bare verdict.

What is safe to build first, and what this scaffold points at:
  - allergy matching against Customer.allergies, normalized through RxNorm
    ingredient codes (deterministic, checkable, no clinical inference);
  - adherence: gaps between fills versus days supply, which is arithmetic;
  - duplicate therapy: two active prescriptions sharing an ingredient class.

Interaction severity grading is the part that needs a real source.
"""

from typing import Any

from sqlmodel import Session

from app.ai.base import AIModule, ModuleResult, ModuleStatus, NotImplementedYet, register


class ClinicalChecksModule(AIModule):
    key = "clinical_checks"
    name = "Interaction, allergy and adherence checks"
    description = (
        "Checks a pending fill against the customer's allergies and active prescriptions, and "
        "scores refill adherence from fill gaps."
    )
    status = ModuleStatus.PLANNED
    requires = [
        "RxNorm ingredient mapping for every NDC",
        "a licensed interaction source before any severity is displayed",
        "structured allergy field (Customer.allergies is free text today)",
    ]

    def run(self, session: Session, **kwargs: Any) -> ModuleResult:
        raise NotImplementedYet(
            "Clinical checks are deliberately disabled. Build allergy matching and adherence "
            "first (both deterministic); do not ship interaction severity without a licensed source."
        )


clinical_module = register(ClinicalChecksModule())
