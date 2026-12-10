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


# --- the data mode split --------------------------------------------------
#
# These are the rules that stop a real pharmacy's name appearing above a
# number this system invented. Every one of them is a line somebody could
# delete in a refactor without the page looking any different in demo mode.


def _store(**overrides):
    from app.models import Store

    fields = {
        "name": "RxOnHand Ozone Park",
        "source_name": "101 Rx Pharmacy Inc",
        "npi": "1831328426",
        "street": "9718 101ST Ave",
        "city": "Ozone Park",
        "state": "NY",
        "postal_code": "11416",
        "latitude": 40.6848,
        "longitude": -73.8440,
        "phone": "917-300-7579",
    }
    fields.update(overrides)
    return Store(**fields)


def test_rxonhand_mode_shows_the_invented_chain_name():
    from app.api.routes.public import store_identity

    identity = store_identity(_store(), "rxonhand")
    assert identity["name"] == "RxOnHand Ozone Park"


def test_real_mode_shows_the_operator_nppes_records():
    from app.api.routes.public import store_identity

    identity = store_identity(_store(), "real")
    assert identity["name"] == "101 Rx Pharmacy Inc"


def test_real_mode_drops_the_seeded_opening_hours():
    """hours_note is a default string, identical on every store.

    Harmless above an invented chain. Above a named business it is a
    fabricated fact about when that business is open, and someone could drive
    there on it.
    """
    from app.api.routes.public import store_identity

    assert store_identity(_store(), "rxonhand")["hours"]
    assert store_identity(_store(), "real")["hours"] is None


def test_a_store_without_registry_provenance_is_not_real_data():
    """A seeded branch has an invented address and a 555 number.

    The first version of real mode fell back to the chain name for these,
    which put invented branches into a list labelled "Real data" next to
    genuine ones with nothing to tell them apart. Caught by looking at the
    running app, where a seeded Lindenhurst store with phone 631-555-3860 was
    being served as real.
    """
    from app.api.routes.public import from_the_registry

    assert from_the_registry(_store(npi="1234567890")) is True
    assert from_the_registry(_store(npi=None)) is False
    assert from_the_registry(_store(npi="1234567890", source_name=None)) is False
    assert from_the_registry(_store(npi="", source_name="")) is False


def test_an_unrecognised_mode_falls_back_to_the_invented_chain():
    """Defaulting the other way would let a typo in a query string promote
    invented stock and prices onto real pharmacy names."""
    from app.api.routes.public import resolve_mode

    assert resolve_mode("real") == "real"
    assert resolve_mode("rxonhand") == "rxonhand"
    for junk in ("REAL", "", "true", "1", "rea", "production"):
        assert resolve_mode(junk) == "rxonhand", junk


def test_a_drug_cms_does_not_price_shows_no_price_rather_than_zero():
    from app.api.routes.public import acquisition_price
    from app.models import Drug

    unpriced = Drug(ndc_code="1", name="X", generic_name="x", form="tablet", strength="1 mg")
    assert acquisition_price(unpriced) is None


def test_the_acquisition_price_carries_its_unit_week_and_what_it_is_not():
    """A bare number here would read as the price at that counter."""
    from app.api.routes.public import acquisition_price
    from app.models import Drug

    priced = Drug(
        ndc_code="1", name="X", generic_name="x", form="tablet", strength="1 mg",
        nadac_per_unit=0.31247, nadac_pricing_unit="EA", nadac_effective="02/11/2026",
    )
    price = acquisition_price(priced)
    assert price["per_unit"] == 0.3125
    assert price["pricing_unit"] == "EA"
    assert price["effective"] == "02/11/2026"
    assert "Not a retail price" in price["basis"]
    # The acronym is in the label so a reader can go and check the figure.
    assert "NADAC" in price["source"]
    assert "Acquisition" in price["source"]
