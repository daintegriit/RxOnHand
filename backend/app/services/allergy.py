"""Matching a patient's stated allergy against a drug's pharmacologic class.

A patient record says "penicillin". A drug record says
"Penicillin-class Antibacterial [EPC]". Connecting the two is the whole job,
and the way it fails matters more than the way it succeeds.

The rule this module is built around: **not understanding an allergy is not
the same as finding no conflict.** A check that answers "no conflict" when it
simply could not parse "sulfa drugs" is worse than no check at all, because it
converts a gap in the data into a clean bill of health. Every unrecognised term
is reported as unevaluated, by name, so a pharmacist knows exactly what the
system did and did not look at.

What this is not: a substitute for a clinical allergy-checking service. It
covers common allergy terms against classes openFDA publishes. It will miss
things. It is an aid to a pharmacist who is already checking, not a
replacement for one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Patient-facing allergy terms mapped to substrings that appear in openFDA's
# pharmacologic class strings. Deliberately small and explicit: every entry is
# one a pharmacist could check, rather than a fuzzy match nobody can audit.
ALLERGY_TERMS: dict[str, tuple[str, ...]] = {
    "penicillin": ("penicillin",),
    "amoxicillin": ("penicillin",),
    "ampicillin": ("penicillin",),
    "cephalosporin": ("cephalosporin", "cephem"),
    "sulfa": ("sulfonamide",),
    "sulfonamide": ("sulfonamide",),
    "nsaid": ("nonsteroidal anti-inflammatory",),
    "ibuprofen": ("nonsteroidal anti-inflammatory",),
    "naproxen": ("nonsteroidal anti-inflammatory",),
    "aspirin": ("nonsteroidal anti-inflammatory", "salicylate"),
    "statin": ("hmg-coa reductase inhibitor",),
    "ace inhibitor": ("angiotensin-converting enzyme inhibitor",),
    "lisinopril": ("angiotensin-converting enzyme inhibitor",),
    "macrolide": ("macrolide",),
    "erythromycin": ("macrolide",),
    "azithromycin": ("macrolide",),
    "tetracycline": ("tetracycline",),
    "doxycycline": ("tetracycline",),
    "fluoroquinolone": ("quinolone",),
    "ciprofloxacin": ("quinolone",),
    "opioid": ("opioid",),
    "codeine": ("opioid",),
    "morphine": ("opioid",),
    "oxycodone": ("opioid",),
    "benzodiazepine": ("benzodiazepine",),
    "ssri": ("serotonin reuptake inhibitor",),
    "sertraline": ("serotonin reuptake inhibitor",),
    "insulin": ("insulin",),
    "heparin": ("heparin",),
    "warfarin": ("vitamin k antagonist",),
    "ondansetron": ("serotonin-3 receptor antagonist",),
}

# Allergies that are real and have nothing to do with a drug's class. Recording
# them as "could not evaluate" would bury the genuine gaps in noise.
NON_DRUG_ALLERGIES = {
    "latex", "adhesive", "tape", "iodine", "shellfish", "peanut", "peanuts",
    "egg", "eggs", "soy", "gluten", "dust", "pollen", "none", "nka", "nkda",
    "no known allergies", "no known drug allergies",
}


@dataclass(frozen=True)
class AllergyFinding:
    stated: str              # what the record says, verbatim
    matched_class: str       # the drug class it collides with
    drug_name: str


@dataclass(frozen=True)
class AllergyCheck:
    conflicts: list[AllergyFinding]
    unevaluated: list[str]   # stated allergies this module could not interpret
    checked: list[str]       # stated allergies it could

    @property
    def is_clear(self) -> bool:
        """True only when something was actually checked and nothing collided.

        An empty conflict list with nothing evaluated is not 'clear' — it is
        'unknown', and the distinction is the point of this module.
        """
        return not self.conflicts and bool(self.checked)


def split_allergies(raw: str | None) -> list[str]:
    """Customer.allergies is free text. Split on the separators people use."""
    if not raw:
        return []
    parts = re.split(r"[,;/]| and ", raw, flags=re.IGNORECASE)
    return [p.strip() for p in parts if p.strip()]


def drug_classes(pharm_classes: str | None) -> list[str]:
    if not pharm_classes:
        return []
    return [c.strip().lower() for c in pharm_classes.split(",") if c.strip()]


def check(stated_allergies: str | None, drug_name: str, pharm_classes: str | None) -> AllergyCheck:
    """Compare one patient's allergies against one drug."""
    classes = drug_classes(pharm_classes)
    conflicts: list[AllergyFinding] = []
    unevaluated: list[str] = []
    checked: list[str] = []

    for stated in split_allergies(stated_allergies):
        normalized = stated.lower().strip().rstrip("s")
        lookup = stated.lower().strip()

        if lookup in NON_DRUG_ALLERGIES or normalized in NON_DRUG_ALLERGIES:
            continue

        keywords = ALLERGY_TERMS.get(lookup) or ALLERGY_TERMS.get(normalized)
        if keywords is None:
            # Try the first word: "sulfa drugs" -> "sulfa".
            head = lookup.split()[0] if lookup.split() else ""
            keywords = ALLERGY_TERMS.get(head) or ALLERGY_TERMS.get(head.rstrip("s"))

        if keywords is None:
            unevaluated.append(stated)
            continue

        checked.append(stated)
        if not classes:
            # The drug has no class data, so this allergy could not actually be
            # checked against it. Say so rather than counting it as clear.
            checked.pop()
            unevaluated.append(stated)
            continue

        hit = next(
            (c for c in classes if any(keyword in c for keyword in keywords)),
            None,
        )
        if hit:
            conflicts.append(
                AllergyFinding(stated=stated, matched_class=hit, drug_name=drug_name)
            )

    return AllergyCheck(conflicts=conflicts, unevaluated=unevaluated, checked=checked)
