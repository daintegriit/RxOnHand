"""Importers for public federal reference data.

Three sources, none of which require a key:

  NPPES    — every licensed US pharmacy, with address and NPI.
             https://npiregistry.cms.hhs.gov/api/
  Census   — address to coordinates. NPPES has no lat/lon of its own.
             https://geocoding.geo.census.gov/
  openFDA  — the NDC directory: real products, real NDCs, real strengths.
             https://api.fda.gov/drug/ndc.json

What this is and is not for:

Store locations become real *sites* operating as RxOnHand branches, with the
source NPI recorded so the provenance is in the data. The real operator's name
is deliberately not displayed. Every stock level and price in this system is
simulated, and putting an invented figure under a real business's name would
be a fabricated record about that business — the distinction GoodRx observes by
publishing contracted prices and saying nothing at all about inventory.

Drug data has no such problem: an NDC, a generic name and a strength are facts
about a product, not claims about anyone's business.

Parsing is separated from fetching throughout so the shape-handling can be
tested against fixtures without network access.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Protocol

# Community/Retail Pharmacy, and the two neighbours worth including.
RETAIL_PHARMACY_TAXONOMIES = {
    "3336C0003X",  # Community/Retail Pharmacy
    "3336C0002X",  # Clinic Pharmacy
    "3336I0012X",  # Institutional Pharmacy
}

NPPES_URL = "https://npiregistry.cms.hhs.gov/api/"
CENSUS_URL = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
OPENFDA_NDC_URL = "https://api.fda.gov/drug/ndc.json"


class Fetcher(Protocol):
    """Anything that can GET a URL and return parsed JSON."""

    def __call__(self, url: str, params: dict[str, str]) -> dict: ...


@dataclass(frozen=True)
class PharmacySite:
    npi: str
    source_name: str          # the real operator; recorded, never displayed
    street: str
    city: str
    state: str
    postal_code: str
    phone: str | None = None
    latitude: float | None = None
    longitude: float | None = None

    @property
    def one_line(self) -> str:
        return f"{self.street}, {self.city}, {self.state} {self.postal_code}"


@dataclass(frozen=True)
class DrugProduct:
    product_ndc: str
    name: str
    generic_name: str
    brand_names: str
    dosage_form: str
    strength: str
    dea_schedule: str | None
    labeler: str
    marketing_category: str = ""
    # Established Pharmacologic Class and friends, e.g.
    # "Penicillin-class Antibacterial [EPC]". This is what makes an allergy
    # check real rather than a hand-maintained list of drug names.
    pharm_classes: tuple[str, ...] = ()
    # The full form as openFDA states it. dosage_form above is truncated at the
    # first comma for display, which is fine for a label and wrong for deciding
    # whether two products are the same thing: it turns both "TABLET" and
    # "TABLET, FILM COATED, EXTENDED RELEASE" into "tablet".
    full_dosage_form: str = ""

    @property
    def is_otc(self) -> bool:
        """openFDA's marketing category is the authority on this.

        Guessing from the drug name gets it wrong in both directions:
        ibuprofen is over the counter at 200 mg and prescription-only at
        600 mg, and the name is identical.
        """
        return "OTC" in self.marketing_category.upper()

    @property
    def comparable_key(self) -> tuple[str, str]:
        """What has to match for two products to be worth comparing on price.

        A generic at 50 ug beside a brand at 88 ug is not a price comparison,
        it is two different prescriptions. Neither is immediate-release
        oxycodone beside extended-release OxyContin at the same strength —
        which is why this uses the full dosage form and not the truncated one.
        """
        form = (self.full_dosage_form or self.dosage_form).strip().lower()
        # Release profile is the part that matters and the part the truncation
        # throws away. Normalise the rest so punctuation differences don't
        # split products that really are the same.
        extended = any(w in form for w in ("extended release", "delayed release", "er", "xr"))
        return (self.strength.strip().lower(), f"{form.split(',')[0]}|{'ER' if extended else 'IR'}")


# --- NPPES ----------------------------------------------------------------


def _title_case(value: str) -> str:
    """NPPES stores names and addresses in upper case. Title-casing is purely
    cosmetic, and deliberately leaves short tokens alone so street suffixes and
    unit designators don't become 'Ste' turning into 'Ste'. Numbers stay put."""
    def fix(word: str) -> str:
        if any(c.isdigit() for c in word):
            return word
        if len(word) <= 2:
            return word.upper() if word.isalpha() else word
        return word.capitalize()

    return " ".join(fix(w) for w in value.split())


# Street-type words, to tell "9718 101ST Ave" from "Store 1".
_STREET_SUFFIX = {
    "ave", "avenue", "blvd", "boulevard", "st", "street", "rd", "road", "dr",
    "drive", "ln", "lane", "pl", "place", "ct", "court", "pkwy", "parkway",
    "tpke", "turnpike", "hwy", "highway", "way", "ter", "terrace", "cir",
    "circle", "plz", "plaza", "sq", "square", "row", "trl", "path", "pike",
}
# Tokens that mark a comma-separated segment as a business name rather than
# part of an address.
_BUSINESS_TOKEN = {
    "inc", "inc.", "llc", "l.l.c.", "corp", "corp.", "co", "co.", "ltd",
    "pharmacy", "pharmacies", "drug", "drugs", "rx", "apothecary", "chemist",
    "incorporated", "pllc", "dba",
}


def _strip_business_name(street: str) -> str:
    """Drop a business name that a provider typed into NPPES address line 1.

    One site in twenty-odd arrives as "101 RX Pharmacy Inc, 9718 101ST Ave",
    because the pharmacist filling in the registration put the business name on
    the street line. Taking the line verbatim then prints a real pharmacy's
    name on a card that also carries an invented price and an invented stock
    count, which is precisely the thing this project will not do. Renaming the
    store is no defence if the real name is still sitting in the address.

    Deliberately conservative: a leading segment is dropped only when it names
    a business AND a later segment actually looks like a street address, so
    "2002 2ND Ave, Store 1" keeps its unit and anything unrecognised is left
    exactly as it came.
    """
    parts = [p.strip() for p in street.split(",") if p.strip()]
    if len(parts) < 2:
        return street

    first = parts[0].lower().split()
    if not any(token in _BUSINESS_TOKEN for token in first):
        return street

    for index, part in enumerate(parts[1:], start=1):
        words = part.lower().split()
        if not words or not words[0][0].isdigit():
            continue
        if any(word.strip(".") in _STREET_SUFFIX for word in words):
            return ", ".join(parts[index:])

    return street


def parse_pharmacy(record: dict) -> PharmacySite | None:
    """Pull a usable site out of one NPPES result, or None.

    Returns None rather than a half-built record when the practice address is
    missing or the taxonomy is not retail: a store with no address cannot be
    geocoded, and a mail-order or hospital pharmacy is not a counter.
    """
    npi = str(record.get("number") or "").strip()
    if not npi:
        return None

    taxonomies = record.get("taxonomies") or []
    codes = {t.get("code") for t in taxonomies}
    if not codes & RETAIL_PHARMACY_TAXONOMIES:
        return None

    basic = record.get("basic") or {}
    if basic.get("status") and basic["status"] != "A":   # A = active
        return None
    name = basic.get("organization_name") or basic.get("name") or ""
    if not name:
        return None

    location = next(
        (a for a in (record.get("addresses") or []) if a.get("address_purpose") == "LOCATION"),
        None,
    )
    if not location or not location.get("address_1") or not location.get("city"):
        return None

    postal = str(location.get("postal_code") or "")
    # NPPES writes ZIP+4 unpunctuated; the five-digit form is what people read.
    if len(postal) == 9 and postal.isdigit():
        postal = postal[:5]

    street = _strip_business_name(_title_case(location["address_1"]))
    # Stripping is conservative, so it can leave a name it could not safely
    # separate from an address ("Corner Apothecary, Suite B" has no street
    # segment to fall back to). Those sites are dropped rather than imported.
    #
    # The asymmetry is the point. Skipping a site costs one row out of many
    # thousands of licensed pharmacies; importing it prints a real business
    # name above a price and a stock count this system invented. A check that
    # could not be completed is not a check that passed.
    if any(word.strip(".,;:").lower() in _BUSINESS_TOKEN for word in street.split()):
        return None

    if location.get("address_2"):
        street = f"{street}, {_title_case(location['address_2'])}"

    return PharmacySite(
        npi=npi,
        source_name=_title_case(name),
        street=street,
        city=_title_case(location["city"]),
        state=(location.get("state") or "").upper(),
        postal_code=postal,
        phone=location.get("telephone_number") or None,
    )


def parse_pharmacies(payload: dict) -> list[PharmacySite]:
    sites = (parse_pharmacy(r) for r in (payload.get("results") or []))
    return [s for s in sites if s is not None]


def fetch_pharmacies(
    fetch: Fetcher, state: str, limit: int = 50, skip: int = 0
) -> list[PharmacySite]:
    payload = fetch(
        NPPES_URL,
        {
            "version": "2.1",
            "state": state,
            "taxonomy_description": "Pharmacy",
            "limit": str(min(limit, 200)),
            "skip": str(skip),
        },
    )
    # NPPES matches `state` against any address on the record, mailing
    # included, so a pharmacy operating in California with a New Jersey
    # mailing address comes back from a New Jersey search. Filter on the
    # practice address, which is the only one that is a counter.
    return [p for p in parse_pharmacies(payload) if p.state == state.upper()]


# --- Census geocoder ------------------------------------------------------


def parse_coordinates(payload: dict) -> tuple[float, float] | None:
    """Census returns x=longitude, y=latitude — in that order, which is the
    opposite of how every other part of this codebase writes a coordinate."""
    matches = ((payload.get("result") or {}).get("addressMatches")) or []
    if not matches:
        return None
    coords = matches[0].get("coordinates") or {}
    try:
        return float(coords["y"]), float(coords["x"])
    except (KeyError, TypeError, ValueError):
        return None


def geocode(fetch: Fetcher, one_line_address: str) -> tuple[float, float] | None:
    payload = fetch(
        CENSUS_URL,
        {
            "address": one_line_address,
            "benchmark": "Public_AR_Current",
            "format": "json",
        },
    )
    return parse_coordinates(payload)


# --- openFDA NDC directory ------------------------------------------------

_STRENGTH_UNIT = re.compile(r"^([\d.]+)\s*([a-zA-Z/%]+)")


def _clean_strength(active_ingredients: list[dict]) -> str:
    """openFDA writes strengths as '20 mg/1', where the /1 means 'per unit'.

    Carrying that through to a label would read as a ratio to anyone who has
    ever seen a concentration, so the trailing /1 is dropped while genuine
    ratios like '100 [iU]/mL' are left intact.
    """
    if not active_ingredients:
        return ""
    raw = (active_ingredients[0].get("strength") or "").strip()
    if not raw:
        return ""
    cleaned = re.sub(r"/1$", "", raw)
    # openFDA uses UCUM units; [iU] is the one that shows up in practice.
    return cleaned.replace("[iU]", "U").strip()


def _is_generic_restated(brand: str, generic: str) -> bool:
    """True when the 'brand name' is really just the generic with packaging
    words round it.

    openFDA frequently puts something like "Prednisone Tablets, USP, 5 MG" in
    brand_name. Comparing the two strings for equality does not catch that, and
    the result is a generic imported and priced as though it were a brand.
    """
    if not brand:
        return True
    brand_l, generic_l = brand.lower(), generic.lower()
    if brand_l == generic_l:
        return True
    # A real brand is a different word. Lipitor does not contain
    # "atorvastatin calcium"; "Prednisone Tablets, USP" does contain
    # "prednisone".
    head = generic_l.split()[0]
    return head in brand_l


def parse_product(record: dict) -> DrugProduct | None:
    ndc = (record.get("product_ndc") or "").strip()
    generic = (record.get("generic_name") or "").strip()
    if not ndc or not generic:
        return None
    if record.get("finished") is False:
        return None   # bulk ingredient, not a dispensable product

    brand = (record.get("brand_name") or "").strip()
    brand_names = "" if _is_generic_restated(brand, generic) else brand

    return DrugProduct(
        product_ndc=ndc,
        name=_title_case(brand or generic),
        generic_name=generic.lower(),
        brand_names=brand_names,
        dosage_form=(record.get("dosage_form") or "").split(",")[0].strip().lower(),
        strength=_clean_strength(record.get("active_ingredients") or []),
        dea_schedule=(record.get("dea_schedule") or "").strip() or None,
        labeler=(record.get("labeler_name") or "").strip(),
        marketing_category=(record.get("marketing_category") or "").strip(),
        full_dosage_form=(record.get("dosage_form") or "").strip(),
        pharm_classes=tuple(
            c.strip() for c in (record.get("pharm_class") or []) if c and c.strip()
        ),
    )


def parse_products(payload: dict) -> list[DrugProduct]:
    products = (parse_product(r) for r in (payload.get("results") or []))
    return [p for p in products if p is not None]


def exact_generic(products: list[DrugProduct], wanted: str) -> list[DrugProduct]:
    """Keep only products whose generic name IS the wanted one.

    A substring search for "albuterol sulfate" also matches "Ipratropium
    Bromide and Albuterol Sulfate", which is a different drug with a different
    indication. Combination products are filtered out here rather than being
    quietly accepted as the thing that was asked for.
    """
    target = wanted.strip().lower()
    return [p for p in products if p.generic_name.strip().lower() == target]


def fetch_products(fetch: Fetcher, generic_name: str, limit: int = 20) -> list[DrugProduct]:
    """Look up one generic in the NDC directory.

    No marketing_category filter. Restricting to ANDA returns only generics,
    which silently excludes every biologic — insulin among them, since it is
    licensed under a BLA. The exact-name filter below does the narrowing that
    the category filter was wrongly being used for.

    Spaces, not '+', in the search value: a plus in a params dict is encoded
    as %2B and arrives as a literal plus, which openFDA answers with a 500.
    """
    payload = fetch(
        OPENFDA_NDC_URL,
        {
            "search": f'generic_name:"{generic_name}"',
            "limit": str(min(limit, 100)),
        },
    )
    products = parse_products(payload)
    return exact_generic(products, generic_name) or products


# --- NADAC (CMS National Average Drug Acquisition Cost) --------------------
#
# The one real price in this system. CMS surveys retail pharmacies and
# publishes, weekly, what they actually pay per unit for each NDC.
#
# What it is not, and the distinction has to survive all the way to the
# screen: NADAC is an ACQUISITION cost, not a retail price. A pharmacy's cash
# price is this plus a dispensing fee plus margin, and it varies by store,
# by insurer and by discount card. Presenting NADAC as "the price at this
# pharmacy" would be a different false claim from the one we just removed,
# wearing a citation. Every field below carries the unit and the week so the
# label can say exactly what the number is.


@dataclass(frozen=True)
class AcquisitionCost:
    ndc: str                  # as published, 11-digit packaged
    description: str
    per_unit: float
    pricing_unit: str         # EA, ML or GM -- a price without it is meaningless
    effective_date: str       # as published
    is_generic: bool
    is_otc: bool


def _nadac_key(header: str) -> str:
    """Normalise a header cell so the parser survives CMS's spelling.

    The weekly file has shipped its headers as "NDC Description" and as
    "ndc_description" at different times, and the column order moves. Matching
    on a normalised key rather than a position means a reformat shows up as a
    missing column with a clear error, instead of prices silently landing in
    the wrong field.
    """
    return re.sub(r"[^a-z0-9]+", "_", header.strip().lower()).strip("_")


_NADAC_COLUMNS = {
    "ndc": ("ndc",),
    "description": ("ndc_description", "description"),
    "per_unit": ("nadac_per_unit", "nadac_per_unit_cost"),
    "pricing_unit": ("pricing_unit",),
    "effective_date": ("effective_date",),
    "classification": ("classification_for_rate_setting", "classification"),
    "otc": ("otc", "otc_indicator"),
}


def parse_acquisition_costs(rows: list[dict[str, str]]) -> list[AcquisitionCost]:
    """Parse already-read CSV rows. Fetching is separate, as everywhere here.

    Rows that cannot be read are skipped rather than defaulted: a price is the
    one field in this file worth having, and a zero standing in for an
    unparseable one is worse than the drug having no price at all.
    """
    if not rows:
        return []

    available = {_nadac_key(h): h for h in rows[0]}
    resolved: dict[str, str] = {}
    for field, candidates in _NADAC_COLUMNS.items():
        match = next((available[c] for c in candidates if c in available), None)
        if match is None and field in ("ndc", "per_unit", "pricing_unit"):
            raise ValueError(
                f"The NADAC file has no column for {field}. "
                f"Columns found: {', '.join(sorted(available))}"
            )
        if match is not None:
            resolved[field] = match

    costs: list[AcquisitionCost] = []
    for row in rows:
        raw_price = (row.get(resolved["per_unit"]) or "").strip()
        try:
            per_unit = float(raw_price)
        except ValueError:
            continue
        if per_unit <= 0:
            continue

        ndc = (row.get(resolved["ndc"]) or "").strip()
        if not ndc:
            continue

        classification = (row.get(resolved.get("classification", "")) or "").strip().upper()
        otc = (row.get(resolved.get("otc", "")) or "").strip().upper()

        costs.append(
            AcquisitionCost(
                ndc=ndc,
                description=(row.get(resolved.get("description", "")) or "").strip(),
                per_unit=per_unit,
                pricing_unit=(row.get(resolved["pricing_unit"]) or "").strip().upper(),
                effective_date=(row.get(resolved.get("effective_date", "")) or "").strip(),
                # "G" is generic; brand is "B", "B-ANDA" or "B-BIO".
                is_generic=classification.startswith("G"),
                is_otc=otc.startswith("Y"),
            )
        )
    return costs


def costs_by_product(costs: list[AcquisitionCost]) -> dict[str, AcquisitionCost]:
    """Index by labeler+product so NADAC's packaged NDCs meet openFDA's.

    NADAC publishes a row per package (5-4-2); openFDA's product_ndc is 5-4.
    Several package sizes of the same product share a per-unit cost that is
    usually identical and occasionally differs by a cent, so the first row
    wins and the rest are ignored rather than averaged: an average of two
    published prices is a third number nobody published.
    """
    from app.services.ndc import normalize_ndc

    indexed: dict[str, AcquisitionCost] = {}
    for cost in costs:
        key = normalize_ndc(cost.ndc)
        if key and key not in indexed:
            indexed[key] = cost
    return indexed
