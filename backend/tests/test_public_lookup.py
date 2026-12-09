"""Rules the customer-facing endpoint must not quietly lose in a refactor."""

from app.api.routes.public import TYPICAL_FILL_UNITS, availability_bucket
from app.services.geo import bounding_box, haversine_miles

LINDENHURST = (40.6862, -73.3737)
BAY_SHORE = (40.7251, -73.2454)


def test_distance_between_two_known_towns_is_sane():
    miles = haversine_miles(*LINDENHURST, *BAY_SHORE)
    assert 6 < miles < 9  # roughly 7.5 miles along Sunrise Highway


def test_distance_to_self_is_zero():
    assert haversine_miles(*LINDENHURST, *LINDENHURST) == 0


def test_bounding_box_contains_the_point_and_widens_with_radius():
    min_lat, max_lat, min_lon, max_lon = bounding_box(*LINDENHURST, 10)
    assert min_lat < LINDENHURST[0] < max_lat
    assert min_lon < LINDENHURST[1] < max_lon
    wider = bounding_box(*LINDENHURST, 30)
    assert wider[0] < min_lat and wider[1] > max_lat


def test_availability_buckets_never_reveal_a_count():
    assert availability_bucket(0) == "out_of_stock"
    assert availability_bucket(1) == "limited"
    assert availability_bucket(TYPICAL_FILL_UNITS * 3 - 1) == "limited"
    assert availability_bucket(TYPICAL_FILL_UNITS * 3) == "in_stock"
    assert availability_bucket(99999) == "in_stock"


# --- catalog search -------------------------------------------------------


def _drug(session, name, generic, brands, strength="20 mg", ndc="1"):
    from app.models import Drug

    drug = Drug(
        ndc_code=ndc, name=name, generic_name=generic, brand_names=brands,
        form="tablet", strength=strength, unit_cost=1.0, unit_price=2.0,
    )
    session.add(drug)
    session.commit()
    return drug


def test_search_matches_the_name_on_the_bottle(session):
    """A customer types the trade name, not the generic. Both must work."""
    from app.api.routes.public import catalog_matches

    _drug(session, "Atorvastatin", "atorvastatin calcium", "", ndc="1")
    _drug(session, "Lipitor", "atorvastatin calcium", "Lipitor", ndc="2")

    assert [d.name for d in catalog_matches(session, "lipitor")] == ["Lipitor"]
    # The generic finds both products, which is the price comparison.
    assert len(catalog_matches(session, "atorvastatin")) == 2


def test_search_finds_a_drug_by_a_secondary_brand_name(session):
    from app.api.routes.public import catalog_matches

    _drug(session, "Albuterol HFA", "albuterol sulfate", "ProAir, Ventolin", ndc="3")

    assert len(catalog_matches(session, "ventolin")) == 1
    assert len(catalog_matches(session, "proair")) == 1


def test_two_strengths_of_one_generic_both_return(session):
    from app.api.routes.public import catalog_matches

    _drug(session, "Lisinopril", "lisinopril", "Zestril", strength="10 mg", ndc="4")
    _drug(session, "Lisinopril", "lisinopril", "Zestril", strength="20 mg", ndc="5")

    found = catalog_matches(session, "zestril")
    assert [d.strength for d in found] == ["10 mg", "20 mg"]
