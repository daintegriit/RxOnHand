"""Demand characteristics for stores and drugs that carry none of their own.

The seeder's built-in catalogue came with a demand figure per drug and a scale
per store, hand-picked so the simulation looked plausible. Imported reference
data has neither: NPPES knows where a pharmacy is, not how busy it is, and the
openFDA directory knows what a product is, not how often it is dispensed.

These functions supply that, derived deterministically from the record itself
so a reseed produces the same chain rather than a different one each run.

This is simulation, and it is the part of the system that is *not* real. The
NDC, the strength, the address and the coordinates are facts. How much of each
drug moves through each branch is invented here.
"""

from __future__ import annotations

import hashlib

# Rough daily units at demand scale 1.0, by what the product is. A community
# pharmacy moves chronic oral generics by the hundred and inhalers by the few.
BASE_BY_FORM: dict[str, int] = {
    "tablet": 30,
    "capsule": 18,
    "solution": 3,
    "injection": 2,
    "inhaler": 3,
    "aerosol": 3,
    "suspension": 6,
    "cream": 4,
    "ointment": 3,
    "patch": 3,
}
DEFAULT_BASE = 10

# Controlled substances move in smaller volumes and are dispensed in shorter
# supplies, which is also why they are the ones worth watching for diversion.
CONTROLLED_FACTOR = 0.35

# Typical acquisition cost per unit by form, and the markup to cash price.
COST_BY_FORM: dict[str, tuple[float, float]] = {
    "tablet": (0.05, 0.30),
    "capsule": (0.12, 0.55),
    "solution": (28.00, 72.00),
    "injection": (24.00, 61.00),
    "inhaler": (17.50, 42.00),
    "aerosol": (17.50, 42.00),
    "suspension": (0.90, 3.40),
}
DEFAULT_COST = (0.20, 0.80)


def _unit_interval(*parts: object) -> float:
    """A stable number in [0, 1) from the given parts.

    hashlib rather than hash(): Python's string hashing is salted per process,
    so hash() would give a different chain on every run.
    """
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(digest[:4], "big") / 2**32


def store_scale(store) -> float:
    """How busy a branch is, relative to the others. Roughly 0.55 to 1.60."""
    return round(0.55 + _unit_interval("store", store.npi or store.name) * 1.05, 2)


def price_index(store) -> float:
    """Per-branch cash price multiplier, roughly 0.95 to 1.12.

    Real chains do price by location. The spread here is invented; only the
    fact that it varies is modelled.
    """
    return round(0.95 + _unit_interval("price", store.npi or store.name) * 0.17, 3)


def base_daily_units(drug) -> int:
    """Daily units at scale 1.0 for one drug."""
    form = (drug.form or "").lower()
    base = next((v for k, v in BASE_BY_FORM.items() if k in form), DEFAULT_BASE)

    # Spread within a form so every tablet is not identical.
    base *= 0.6 + _unit_interval("demand", drug.ndc_code) * 0.9
    if drug.controlled_schedule:
        base *= CONTROLLED_FACTOR
    # A brand-name product alongside its own generic sells a fraction as much.
    if is_brand(drug):
        base *= 0.18
    return max(int(round(base)), 1)


# Forms whose base cost already reflects specialty pricing. Applying a brand
# multiplier on top of these is what produced an insulin pen at $946.
SPECIALTY_FORMS = ("solution", "injection", "inhaler", "aerosol")
BRAND_MULTIPLIER = 11.0
SPECIALTY_BRAND_MULTIPLIER = 1.4


def is_brand(drug) -> bool:
    """True when this record is the brand-name product rather than the generic."""
    if not drug.brand_names:
        return False
    first = drug.brand_names.split(",")[0].strip().lower()
    return bool(first) and drug.name.lower() == first


def costs(drug) -> tuple[float, float]:
    """(unit_cost, unit_price). Invented — openFDA publishes no price.

    Real acquisition costs are available from CMS's NADAC file, which would
    replace this function entirely and is the obvious next source to wire in.
    """
    form = (drug.form or "").lower()
    cost, price = next((v for k, v in COST_BY_FORM.items() if k in form), DEFAULT_COST)
    jitter = 0.75 + _unit_interval("cost", drug.ndc_code) * 0.6

    if is_brand(drug):
        # A brand tablet costs many times its generic. A brand insulin does
        # not cost many times a specialty base that was already priced as a
        # brand — that double-counts and lands three digits too high.
        specialty = any(f in form for f in SPECIALTY_FORMS)
        jitter *= SPECIALTY_BRAND_MULTIPLIER if specialty else BRAND_MULTIPLIER

    return round(cost * jitter, 2), round(price * jitter, 2)
