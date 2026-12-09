"""NDC and lot-code normalization.

These are the functions that decide whether recalled stock is found. A missed
match leaves recalled product sellable, so the cases below are deliberately
drawn from the formats openFDA and wholesalers actually publish rather than
from tidy examples.
"""

import pytest

from app.services.ndc import (
    extract_lot_codes,
    mentions_all_lots,
    ndc_matches,
    normalize_lot,
    normalize_ndc,
)


# --- NDC ------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("50090-100-01", "500900100"),   # ours: 5-3-2
        ("0093-5056", "000935056"),      # openFDA product_ndc: 4-4
        ("00093-5056", "000935056"),     # already padded
        ("0093-5056-01", "000935056"),   # with package segment
        ("093-5056", "000935056"),       # under-padded labeler
    ],
)
def test_ndc_normalizes_to_eleven_digit_labeler_product(raw, expected):
    assert normalize_ndc(raw) == expected


def test_a_non_ndc_normalizes_to_none_rather_than_a_wrong_answer():
    assert normalize_ndc("not-an-ndc") is None
    assert normalize_ndc("") is None


def test_our_three_segment_ndc_matches_openfdas_two_segment_form():
    """The format gap that would otherwise make every recall a miss."""
    assert ndc_matches("50090-100-01", "50090-100")


def test_padding_differences_do_not_break_a_match():
    assert ndc_matches("0093-5056-01", "00093-5056")


def test_different_products_do_not_match():
    assert not ndc_matches("50090-100-01", "50090-101")
    assert not ndc_matches("50090-100-01", "50091-100")


def test_garbage_never_matches_anything():
    assert not ndc_matches("not-an-ndc", "50090-100")


# --- lot codes ------------------------------------------------------------


def test_lot_matching_ignores_case_and_punctuation():
    assert normalize_lot("abc-123") == normalize_lot("ABC123") == "ABC123"


@pytest.mark.parametrize(
    "code_info,expected",
    [
        ("Lot #: 12345A; Exp: 01/2026", {"12345A"}),
        ("Lots: 1234A, 5678B, 9012C", {"1234A", "5678B", "9012C"}),
        ("NDC 0093-5056-01, Lot# ABC123, Exp. 2025-01", {"ABC123"}),
        ("Batch MFG0921 exp 09/2026", {"MFG0921"}),
        ("", set()),
    ],
)
def test_lot_codes_are_pulled_out_of_free_text(code_info, expected):
    assert extract_lot_codes(code_info) == expected


@pytest.mark.parametrize(
    "date_text",
    ["01/2026", "01/26", "12/31/2026", "2026-01", "2026-01-31", "JAN2026"],
)
def test_expiry_dates_are_not_mistaken_for_lot_codes(date_text):
    """Dates sit next to lot codes in every notice. Treating one as a lot
    would quarantine whichever batch happened to be numbered like a date."""
    assert extract_lot_codes(f"Lot ABC123 exp {date_text}") == {"ABC123"}


def test_the_ndc_in_the_notice_is_not_mistaken_for_a_lot_code():
    assert extract_lot_codes("NDC 0093-5056-01 Lot XYZ789") == {"XYZ789"}


def test_words_without_digits_are_not_lot_codes():
    assert extract_lot_codes("All bottles and cartons affected") == set()


def test_seeder_shaped_lot_codes_survive_a_round_trip():
    """The seeder writes LIS2512789; a notice might write it any of these ways."""
    for text in ["Lot #: LIS2512789", "lot lis2512789", "Lot# LIS-2512789"]:
        assert normalize_lot("LIS2512789") in extract_lot_codes(text)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("All lots within expiry", True),
        ("all lot numbers of the affected product", True),
        ("All product affected", True),
        ("Lot 12345 only", False),
        ("", False),
    ],
)
def test_all_lots_phrasing_is_detected(text, expected):
    """'All lots' is not a parsing failure — it is a different answer, and
    the one case where quarantining everything is correct."""
    assert mentions_all_lots(text) is expected
