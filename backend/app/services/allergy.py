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

# Allergies that are real and have nothing to do with a drug's pharmacologic
# class, plus the phrases people write to mean "asked, none". Both are recorded
# as set aside rather than dropped: a term that vanishes silently is
# indistinguishable from one that was never read.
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
    set_aside: list[str]     # recognised, but not a drug class: latex, NKDA
    on_file: bool            # whether the record held any allergy text at all

    @property
    def is_clear(self) -> bool:
        """True only when every stated allergy was accounted for and none collided.

        Three conditions, all required. Nothing collided; nothing was left
        uninterpreted; and there was something to interpret in the first place.

        The middle one is easy to drop and costly to drop. Without it a record
        reading "penicillin, mystery compound" comes back clear on the strength
        of the half that parsed, which is the exact failure this module exists
        to prevent — and it would be the queue badge, the thing a pharmacist
        actually looks at, that said so.
        """
        return (
            not self.conflicts
            and not self.unevaluated
            and bool(self.checked or self.set_aside)
        )

    @property
    def state(self) -> str:
        """One word for the queue badge: conflict | clear | unknown | none_on_file.

        "none_on_file" is split out from "unknown" because the two call for
        different work by different people. Unknown means somebody wrote
        something this module could not read, and a pharmacist has to read it.
        None on file means nobody has asked the patient yet, and a technician
        can. Collapsing them is not a harmless simplification: most patient
        records carry no allergy text, so the merged state greys out most of
        the queue, and a badge that is nearly always grey is a badge nobody
        reads — including on the row where it means a real conflict could be
        hiding behind text the system could not parse.
        """
        if self.conflicts:
            return "conflict"
        if not self.on_file:
            return "none_on_file"
        if self.is_clear:
            return "clear"
        return "unknown"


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
    stated_list = split_allergies(stated_allergies)
    conflicts: list[AllergyFinding] = []
    unevaluated: list[str] = []
    checked: list[str] = []
    set_aside: list[str] = []

    for stated in stated_list:
        normalized = stated.lower().strip().rstrip("s")
        lookup = stated.lower().strip()

        if lookup in NON_DRUG_ALLERGIES or normalized in NON_DRUG_ALLERGIES:
            # Nothing to match a pharmacologic class against, so this is not a
            # gap in the check -- the check is complete and this term had no
            # part in it. Recorded rather than dropped, so the panel can name
            # what it set aside: a record holding nothing but "latex" is clear
            # with respect to the tablet, and should not read as unverified
            # forever on a question no pharmacist can ever resolve.
            set_aside.append(stated)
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

    return AllergyCheck(
        conflicts=conflicts,
        unevaluated=unevaluated,
        checked=checked,
        set_aside=set_aside,
        on_file=bool(stated_list),
    )
