"""Parsing public reference data: NPPES, the Census geocoder, openFDA NDC.

All fixtures, no network. These guard the shape-handling — the parts that
break silently when an upstream response is not quite what was assumed.
"""

import pytest

from app import demand
from app.models import Drug, Store
from app.services import reference_data as rd


# --- NPPES ----------------------------------------------------------------


def nppes_record(**overrides) -> dict:
    base = {
        "number": "1234567890",
        "basic": {"organization_name": "WALGREEN CO", "status": "A"},
        "taxonomies": [{"code": "3336C0003X", "desc": "Pharmacy", "primary": True}],
        "addresses": [
            {"address_purpose": "MAILING", "address_1": "PO BOX 999",
             "city": "DEERFIELD", "state": "IL", "postal_code": "600150999"},
            {"address_purpose": "LOCATION", "address_1": "1200 MAIN AVE",
             "city": "CLIFTON", "state": "NJ", "postal_code": "070111234",
             "telephone_number": "973-555-0100"},
        ],
    }
    base.update(overrides)
    return base


def test_the_practice_address_is_used_not_the_mailing_address():
    """A mailing address is often a corporate PO box in another state.
    Geocoding it would put the branch a thousand miles from the counter."""
    site = rd.parse_pharmacy(nppes_record())
    assert site.city == "Clifton"
    assert site.state == "NJ"
    assert site.street == "1200 Main Ave"


def test_zip_plus_four_is_reduced_to_five_digits():
    assert rd.parse_pharmacy(nppes_record()).postal_code == "07011"


@pytest.mark.parametrize(
    "overrides,why",
    [
        ({"taxonomies": [{"code": "3336M0002X"}]}, "mail order is not a counter"),
        ({"basic": {"organization_name": "X", "status": "D"}}, "deactivated NPI"),
        ({"addresses": [{"address_purpose": "MAILING", "address_1": "PO BOX 1",
                         "city": "C", "state": "NJ", "postal_code": "07011"}]},
         "no practice address to geocode"),
        ({"number": ""}, "no NPI"),
    ],
)
def test_unusable_records_are_rejected_rather_than_half_built(overrides, why):
    assert rd.parse_pharmacy(nppes_record(**overrides)) is None, why


def test_a_business_name_typed_into_the_street_line_is_removed():
    """NPPES address line 1 is whatever the registrant typed.

    One site in twenty-odd arrives as "101 RX PHARMACY INC, 9718 101ST AVE"
    because the pharmacist put the business name on the street line. Printed
    verbatim it puts a real pharmacy's name on a card carrying an invented
    price and an invented stock count, which is the one thing this project
    will not do. Renaming the store does not help while the real name is
    still in the address.
    """
    record = nppes_record(addresses=[
        {"address_purpose": "LOCATION", "address_1": "101 RX PHARMACY INC, 9718 101ST AVE",
         "city": "OZONE PARK", "state": "NY", "postal_code": "11416"},
    ])
    assert rd.parse_pharmacy(record).street == "9718 101ST Ave"


def test_a_unit_number_after_a_comma_is_not_mistaken_for_a_business_name():
    record = nppes_record(addresses=[
        {"address_purpose": "LOCATION", "address_1": "2002 2ND AVE, STORE 1",
         "city": "NEW YORK", "state": "NY", "postal_code": "10029"},
    ])
    assert rd.parse_pharmacy(record).street == "2002 2ND Ave, Store 1"


def test_a_street_line_that_cannot_be_cleaned_is_dropped_entirely():
    """"Corner Apothecary, Suite B" has no street segment to fall back on.

    Skipping the site costs one row out of many thousands of licensed
    pharmacies. Importing it would display a real business name over invented
    data. A check that could not be completed is not a check that passed.
    """
    record = nppes_record(addresses=[
        {"address_purpose": "LOCATION", "address_1": "CORNER APOTHECARY, SUITE B",
         "city": "NEWARK", "state": "NJ", "postal_code": "07102"},
    ])
    assert rd.parse_pharmacy(record) is None


# --- Census geocoder ------------------------------------------------------


def test_census_x_and_y_are_longitude_and_latitude_in_that_order():
    """The one thing that silently puts every branch in the wrong hemisphere."""
    payload = {"result": {"addressMatches": [{"coordinates": {"x": -74.1638, "y": 40.8584}}]}}
    assert rd.parse_coordinates(payload) == (40.8584, -74.1638)


@pytest.mark.parametrize(
    "payload",
    [
        {"result": {"addressMatches": []}},
        {"result": {"addressMatches": [{"coordinates": {}}]}},
        {},
    ],
)
def test_an_unmatched_address_yields_none(payload):
    assert rd.parse_coordinates(payload) is None


# --- openFDA NDC ----------------------------------------------------------


def ndc_record(**overrides) -> dict:
    base = {
        "product_ndc": "0093-5056",
        "generic_name": "Atorvastatin Calcium",
        "brand_name": "Atorvastatin Calcium",
        "labeler_name": "Teva",
        "dosage_form": "TABLET, FILM COATED",
        "finished": True,
        "active_ingredients": [{"name": "ATORVASTATIN CALCIUM", "strength": "20 mg/1"}],
    }
    base.update(overrides)
    return base


def test_the_per_unit_suffix_is_stripped_from_a_strength():
    """openFDA writes '20 mg/1' meaning 20 mg per unit. Left alone it reads as
    a concentration to anyone who has seen one."""
    assert rd.parse_product(ndc_record()).strength == "20 mg"


def test_a_genuine_ratio_is_left_intact():
    product = rd.parse_product(ndc_record(
        active_ingredients=[{"name": "INSULIN GLARGINE", "strength": "100 [iU]/mL"}]))
    assert product.strength == "100 U/mL"


def test_a_brand_name_echoing_the_generic_is_not_a_brand():
    assert rd.parse_product(ndc_record()).brand_names == ""


def test_a_real_brand_name_is_kept():
    product = rd.parse_product(ndc_record(brand_name="Lipitor"))
    assert product.brand_names == "Lipitor"
    assert product.name == "Lipitor"


def test_an_unfinished_bulk_ingredient_is_not_a_dispensable_product():
    assert rd.parse_product(ndc_record(finished=False)) is None


def test_a_dea_schedule_is_carried_through():
    assert rd.parse_product(ndc_record(dea_schedule="CII")).dea_schedule == "CII"


# --- demand profiles ------------------------------------------------------


def a_store(**kw) -> Store:
    return Store(name=kw.get("name", "RxOnHand Clifton"), street="1 A St", city="Clifton",
                 state="NJ", postal_code="07011", latitude=40.85, longitude=-74.16,
                 npi=kw.get("npi", "1234567890"))


def a_drug(**kw) -> Drug:
    return Drug(ndc_code=kw.get("ndc", "0093-5056"), name=kw.get("name", "Atorvastatin"),
                generic_name=kw.get("generic", "atorvastatin calcium"),
                brand_names=kw.get("brands", ""), form=kw.get("form", "tablet"),
                strength="20 mg", controlled_schedule=kw.get("schedule"))


def test_demand_profiles_are_stable_across_runs():
    """Derived with hashlib rather than hash(), whose string seed is salted per
    process — so an identical reseed would otherwise produce a different chain."""
    assert demand.store_scale(a_store()) == demand.store_scale(a_store())
    assert demand.base_daily_units(a_drug()) == demand.base_daily_units(a_drug())


def test_controlled_substances_move_in_smaller_volumes():
    plain = demand.base_daily_units(a_drug(ndc="0000-0001"))
    controlled = demand.base_daily_units(a_drug(ndc="0000-0001", schedule="CII"))
    assert controlled < plain


def test_a_brand_costs_far_more_than_its_generic():
    generic_cost, _ = demand.costs(a_drug(ndc="0000-0002", name="Atorvastatin"))
    brand_cost, _ = demand.costs(a_drug(ndc="0000-0002", name="Lipitor", brands="Lipitor"))
    assert brand_cost > generic_cost * 5


def test_a_specialty_brand_is_not_marked_up_twice():
    """Insulin's base cost is already specialty pricing. Applying the tablet
    brand multiplier on top produced a pen at $946."""
    cost, price = demand.costs(
        a_drug(ndc="0088-2220", name="Lantus", brands="Lantus", form="injection, solution")
    )
    assert 15 < cost < 120, f"insulin acquisition cost out of range: {cost}"
    assert price < 300, f"insulin price out of range: {price}"


# --- filters that only showed up against the live feeds ------------------


def test_a_pharmacy_in_another_state_is_rejected():
    """NPPES matches `state` against any address on the record. A California
    pharmacy with a New Jersey mailing address came back from a New Jersey
    search and became a branch three thousand miles from the chain."""
    payload = {"results": [
        nppes_record(),
        nppes_record(number="2", addresses=[
            {"address_purpose": "MAILING", "address_1": "PO BOX 7", "city": "TRENTON",
             "state": "NJ", "postal_code": "08608"},
            {"address_purpose": "LOCATION", "address_1": "500 BROADWAY", "city": "SAN DIEGO",
             "state": "CA", "postal_code": "92101"},
        ]),
    ]}
    kept = rd.fetch_pharmacies(lambda url, params: payload, state="NJ")
    assert [s.state for s in kept] == ["NJ"]


def test_a_combination_product_is_not_accepted_as_the_single_ingredient():
    """Searching "albuterol sulfate" also matches "Ipratropium Bromide and
    Albuterol Sulfate", which is a different drug with a different indication."""
    payload = {"results": [
        ndc_record(product_ndc="62135-831",
                   generic_name="Ipratropium Bromide And Albuterol Sulfate",
                   brand_name="", dosage_form="SOLUTION"),
        ndc_record(product_ndc="0173-0682", generic_name="Albuterol Sulfate",
                   brand_name="Ventolin HFA", dosage_form="AEROSOL, METERED"),
    ]}
    got = rd.fetch_products(lambda url, params: payload, "albuterol sulfate")
    assert [p.product_ndc for p in got] == ["0173-0682"]


def test_a_biologic_is_findable():
    """The previous query forced marketing_category:ANDA, which is generics
    only — so every biologic, insulin included, was excluded by construction."""
    payload = {"results": [ndc_record(
        product_ndc="0088-2220", generic_name="Insulin Glargine", brand_name="Lantus",
        dosage_form="INJECTION, SOLUTION",
        active_ingredients=[{"name": "INSULIN GLARGINE", "strength": "100 [iU]/mL"}],
    )]}
    got = rd.fetch_products(lambda url, params: payload, "insulin glargine")
    assert len(got) == 1 and got[0].name == "Lantus"


# --- brand detection and pairing -----------------------------------------


@pytest.mark.parametrize(
    "generic,brand_field,expected,why",
    [
        ("Prednisone", "Prednisone Tablets, Usp, 5 MG", "",
         "openFDA puts the generic description in brand_name"),
        ("Ibuprofen", "Ibuprofen 200mg Caplets", "", "generic plus packaging words"),
        ("Levothyroxine Sodium", "Levothyroxine Sodium", "", "identical"),
        ("Atorvastatin Calcium", "Lipitor", "Lipitor", "a real brand"),
        ("Albuterol Sulfate", "Ventolin HFA", "Ventolin HFA", "a real brand"),
    ],
)
def test_a_generic_restated_is_not_a_brand(generic, brand_field, expected, why):
    """Comparing the two strings for equality misses the common case, and the
    result is a generic imported and priced as though it were a brand."""
    product = rd.parse_product(ndc_record(generic_name=generic, brand_name=brand_field))
    assert product.brand_names == expected, why


def test_products_are_comparable_only_at_the_same_strength_and_form():
    """A generic at 50 ug beside a brand at 88 ug is two prescriptions, not a
    price comparison."""
    same = ndc_record(product_ndc="1", brand_name="Lipitor")
    other_strength = ndc_record(
        product_ndc="2", brand_name="Unithroid",
        active_ingredients=[{"name": "X", "strength": "88 ug/1"}])
    other_form = ndc_record(product_ndc="3", brand_name="Xanax", dosage_form="SOLUTION")

    generic = rd.parse_product(ndc_record(product_ndc="0"))
    assert rd.parse_product(same).comparable_key == generic.comparable_key
    assert rd.parse_product(other_strength).comparable_key != generic.comparable_key
    assert rd.parse_product(other_form).comparable_key != generic.comparable_key


@pytest.mark.parametrize(
    "category,expect_otc",
    [("OTC MONOGRAPH FINAL", True), ("OTC MONOGRAPH NOT FINAL", True),
     ("ANDA", False), ("NDA", False), ("BLA", False), ("", False)],
)
def test_prescription_status_comes_from_the_marketing_category(category, expect_otc):
    """Guessing from the drug name fails in both directions: ibuprofen is over
    the counter at 200 mg and prescription-only at 600 mg, same name."""
    assert rd.parse_product(ndc_record(marketing_category=category)).is_otc is expect_otc


def test_extended_release_is_not_comparable_to_immediate_release():
    """OxyContin 20 mg and oxycodone 20 mg look like the same product at two
    prices. They are different drugs with different dosing. The display form
    is truncated at the first comma, which erases exactly the word that
    distinguishes them."""
    immediate = rd.parse_product(ndc_record(
        product_ndc="1", generic_name="Oxycodone Hydrochloride",
        brand_name="Oxycodone Hydrochloride", dosage_form="TABLET"))
    extended = rd.parse_product(ndc_record(
        product_ndc="2", generic_name="Oxycodone Hydrochloride",
        brand_name="Oxycontin", dosage_form="TABLET, FILM COATED, EXTENDED RELEASE"))

    assert immediate.dosage_form == extended.dosage_form == "tablet"
    assert immediate.comparable_key != extended.comparable_key


def test_a_cosmetic_coating_difference_does_not_split_a_real_pair():
    """The reverse failure: being too strict would stop atorvastatin pairing
    with Lipitor because one record says 'TABLET' and the other
    'TABLET, FILM COATED'."""
    plain = rd.parse_product(ndc_record(product_ndc="1", dosage_form="TABLET"))
    coated = rd.parse_product(ndc_record(
        product_ndc="2", brand_name="Lipitor", dosage_form="TABLET, FILM COATED"))
    assert plain.comparable_key == coated.comparable_key


# --- NADAC ----------------------------------------------------------------


def nadac_rows(csv_text: str) -> list[dict]:
    import csv
    import io

    return list(csv.DictReader(io.StringIO(csv_text)))


NADAC_SAMPLE = """NDC Description,NDC,NADAC_Per_Unit,Effective_Date,Pricing_Unit,\
Pharmacy_Type_Indicator,OTC,Explanation_Code,Classification_for_Rate_Setting
ALBUTEROL SULFATE 90 MCG INHALER,76282067901,0.31247,02/11/2026,EA,C/I,N,1,G
AMOXICILLIN 875 MG TABLET,42708007830,0.14620,02/11/2026,EA,C/I,N,1,G
ELIQUIS 5 MG TABLET,00003089460,8.21330,02/11/2026,EA,C/I,N,1,B
IBUPROFEN 600 MG TABLET,50090812400,0.05910,02/11/2026,EA,C/I,Y,1,G
"""


def test_nadac_rows_are_parsed_with_their_unit_and_week():
    """A price without its pricing unit cannot be labelled honestly."""
    costs = rd.parse_acquisition_costs(nadac_rows(NADAC_SAMPLE))
    assert len(costs) == 4
    albuterol = costs[0]
    assert albuterol.per_unit == 0.31247
    assert albuterol.pricing_unit == "EA"
    assert albuterol.effective_date == "02/11/2026"
    assert albuterol.is_generic is True
    assert costs[2].is_generic is False     # Eliquis is classified B
    assert costs[3].is_otc is True          # ibuprofen 600 mg


def test_a_row_with_no_usable_price_is_skipped_not_defaulted():
    """Zero standing in for an unreadable price would mean the drug is free."""
    costs = rd.parse_acquisition_costs(nadac_rows(
        "NDC,NADAC_Per_Unit,Pricing_Unit\n"
        "42708007830,,EA\n"
        "50090812400,0.00000,EA\n"
        "76282067901,not a number,EA\n"
        "00003089460,8.21330,EA\n"
    ))
    assert [c.ndc for c in costs] == ["00003089460"]


def test_the_parser_survives_a_reformatted_header():
    """CMS has shipped these headers in more than one spelling and order.

    Matching on a normalised key rather than a column position means a
    reformat surfaces as a missing column with a clear error, instead of
    prices landing silently in the wrong field.
    """
    costs = rd.parse_acquisition_costs(nadac_rows(
        "ndc,nadac_per_unit,pricing_unit,ndc_description,"
        "effective_date,classification_for_rate_setting,otc\n"
        "42708007830,0.14620,EA,AMOXICILLIN 875 MG,02/11/2026,G,N\n"
    ))
    assert len(costs) == 1
    assert costs[0].per_unit == 0.14620
    assert costs[0].description == "AMOXICILLIN 875 MG"


def test_a_file_missing_a_required_column_raises_rather_than_importing_nothing():
    """Silently importing zero prices looks identical to a drug CMS doesn't price."""
    with pytest.raises(ValueError, match="no column for"):
        rd.parse_acquisition_costs([{"drug": "AMOXICILLIN", "cost": "0.14"}])


def test_nadac_package_codes_meet_openfda_product_codes():
    """The join that silently yields nothing if it is wrong.

    NADAC publishes the packaged 11-digit NDC (5-4-2); openFDA publishes
    product_ndc as 4-4 or 5-4. Both have to reduce to the same labeler+product
    key, or every drug comes back with no price and the import reports a clean
    run having matched nothing.
    """
    costs = rd.parse_acquisition_costs(nadac_rows(NADAC_SAMPLE))
    indexed = rd.costs_by_product(costs)

    from app.services.ndc import normalize_ndc

    # left: openFDA product_ndc as it is stored on Drug.ndc_code
    assert normalize_ndc("0003-0894") in indexed      # 4-4 against a 5-4-2 row
    assert normalize_ndc("42708-078") in indexed      # 5-4 against a 5-4-2 row
    assert normalize_ndc("76282-679") in indexed


def test_package_sizes_of_one_product_collapse_to_a_single_price():
    """Averaging two published prices would publish a third nobody did."""
    costs = rd.parse_acquisition_costs(nadac_rows(
        "NDC,NADAC_Per_Unit,Pricing_Unit\n"
        "42708007830,0.14620,EA\n"
        "42708007890,0.14630,EA\n"
    ))
    indexed = rd.costs_by_product(costs)
    assert len(indexed) == 1
    assert next(iter(indexed.values())).per_unit == 0.14620
