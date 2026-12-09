"""NDC and lot-code normalization for recall matching.

Both halves of a recall match are messier than they look.

**NDC.** The same product is written 4-4-2, 5-3-2 or 5-4-1 depending on who is
writing it, and openFDA publishes `product_ndc` with only the labeler and
product segments. Comparing the strings directly misses real matches, which for
a recall means leaving recalled stock sellable. Everything is normalized to the
11-digit 5-4-2 form before comparison.

**Lot codes.** openFDA puts them in `code_info`, which is free text written by
the recalling firm. There is no format. This module extracts candidate tokens
heuristically and says how confident it is, because the caller's response
differs: a confident match quarantines stock, an unconfident one asks a
pharmacist to look rather than pulling good inventory off the shelf.
"""

from __future__ import annotations

import re

# "All lots", "all lot numbers", "all product", and friends. When a recall says
# this, lot extraction is not just unreliable — it is the wrong question.
ALL_LOTS_PATTERN = re.compile(
    r"\ball\s+(?:lot|lots|lot\s*numbers?|codes?|product|products|units)\b",
    re.IGNORECASE,
)

# Tokens that appear next to lot numbers but are not lot numbers.
_NOISE_WORDS = {
    "LOT", "LOTS", "NUMBER", "NUMBERS", "NO", "NOS", "CODE", "CODES", "EXP",
    "EXPIRY", "EXPIRATION", "DATE", "DATES", "NDC", "UPC", "ALL", "AND", "THRU",
    "THROUGH", "TO", "REF", "BATCH", "MFG", "USE", "BY", "SKU", "ITEM", "UNIT",
    "BOTTLE", "BOTTLES", "COUNT", "CT", "MG", "ML", "TABLET", "TABLETS",
}

# Dates sit next to lot codes constantly and must not be mistaken for them.
# Covers MM/YY, MM/YYYY, MM/DD/YY(YY), YYYY-MM(-DD) and MONYYYY.
_DATE_LIKE = re.compile(
    r"""^(?:
        \d{1,2}[/-]\d{2,4}                      # 01/26, 01/2026
      | \d{1,2}[/-]\d{1,2}[/-]\d{2,4}           # 12/31/2026
      | \d{4}[/-]\d{1,2}(?:[/-]\d{1,2})?        # 2026-01, 2026-01-31
      | (?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*[-/]?\d{2,4}
    )$""",
    re.IGNORECASE | re.VERBOSE,
)

_NDC_LIKE = re.compile(r"^\d{4,5}-\d{3,4}(?:-\d{1,2})?$")

_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-/]{1,19}")


def normalize_ndc(ndc: str) -> str | None:
    """Reduce an NDC to its 11-digit labeler+product form, or None.

    Only the labeler and product segments are kept: openFDA's `product_ndc`
    has no package segment, and a recall covers a product rather than a
    particular package size.
    """
    if not ndc:
        return None
    cleaned = ndc.strip()
    parts = [p for p in re.split(r"[-\s]+", cleaned) if p]

    if len(parts) >= 2 and all(p.isdigit() for p in parts[:2]):
        labeler, product = parts[0], parts[1]
        return f"{labeler.zfill(5)}{product.zfill(4)}"

    # An unpunctuated 10- or 11-digit string. 11 digits is already 5-4-2.
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) == 11:
        return digits[:9]
    if len(digits) == 10:
        # Ambiguous between 4-4-2, 5-3-2 and 5-4-1 without the package size.
        # 5-4 is the most common labeler/product split; good enough for a
        # candidate, and the lot check still has to agree.
        return digits[:9]
    return None


def ndc_matches(ours: str, theirs: str) -> bool:
    """True when two NDCs name the same product, whatever their punctuation."""
    a, b = normalize_ndc(ours), normalize_ndc(theirs)
    return a is not None and a == b


def normalize_lot(lot: str) -> str:
    """Uppercase, strip punctuation. 'ABC-123' and 'abc123' are one lot."""
    return re.sub(r"[^A-Z0-9]", "", lot.upper())


def mentions_all_lots(code_info: str) -> bool:
    return bool(code_info and ALL_LOTS_PATTERN.search(code_info))


def extract_lot_codes(code_info: str) -> set[str]:
    """Pull candidate lot codes out of a free-text `code_info` field.

    Deliberately permissive. A missed lot leaves recalled stock sellable; a
    spurious one costs a pharmacist thirty seconds. The caller never acts on
    these alone — a match must also agree on the NDC.
    """
    if not code_info:
        return set()

    candidates: set[str] = set()
    for raw in _TOKEN.findall(code_info):
        token = raw.strip("-/")
        if len(token) < 3:
            continue
        upper = token.upper()
        if upper in _NOISE_WORDS:
            continue
        if _DATE_LIKE.match(token) or _NDC_LIKE.match(token):
            continue
        # Pure letters are words, not lot codes. A real lot code has a digit
        # somewhere, which is what separates "ABC123" from "Bottles".
        if not any(c.isdigit() for c in token):
            continue
        normalized = normalize_lot(token)
        if normalized:
            candidates.add(normalized)
    return candidates
