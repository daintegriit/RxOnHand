"""Populate stores and drugs from public federal data.

    python -m app.import_reference --states NJ NY --stores 12

Store sites come from NPPES (real pharmacy addresses, geocoded by the Census
Bureau) and operate as RxOnHand branches, with the source NPI kept for
provenance. Drug products come from the openFDA NDC directory: real NDCs, real
generic names, real strengths.

Run this before `python -m app.seed`. The seeder uses whatever stores and drugs
it finds and only falls back to its built-in lists when the tables are empty,
so the simulated dispensing history is generated over real reference data.

Needs outbound access to npiregistry.cms.hhs.gov, geocoding.geo.census.gov and
api.fda.gov. None of them require a key.
"""

from __future__ import annotations

import argparse
import sys
import time

from sqlmodel import Session, select

from app.core.db import engine, ensure_schema
from app.models import Drug, Store, StorePrice, Supplier
from app.services import reference_data as rd

# The products to look for. Chosen to span what a community pharmacy actually
# turns over: chronic oral generics, an antibiotic, an inhaler, two controlled
# substances, a refrigerated biologic and an expensive anticoagulant.
WANTED_GENERICS = [
    "lisinopril",
    "atorvastatin calcium",
    "metformin hydrochloride",
    "levothyroxine sodium",
    "amlodipine besylate",
    "amoxicillin",
    "albuterol sulfate",
    "sertraline hydrochloride",
    "prednisone",
    "apixaban",
    "oxycodone hydrochloride",
    "alprazolam",
    "insulin glargine",
    "ondansetron",
    "ibuprofen",
]


def http_fetch(url: str, params: dict[str, str]) -> dict:
    import httpx

    response = httpx.get(url, params=params, timeout=30.0, follow_redirects=True)
    if response.status_code == 404:
        return {}
    response.raise_for_status()
    return response.json()


def import_stores(
    session: Session,
    states: list[str],
    wanted: int,
    per_city: int = 1,
    fetch=http_fetch,
) -> int:
    """Real pharmacy sites, geocoded, spread across cities.

    Capping branches per city is deliberate: NPPES returns results in
    registration order, so the first few hundred pharmacies in a state cluster
    into a handful of towns. A chain whose branches sit in three municipalities
    makes the distance search meaningless.

    Branches are allocated round-robin across the states rather than filling
    one before starting the next, so asking for thirty across the tri-state
    area gives roughly ten each instead of thirty in New Jersey.
    """
    # session.exec() on a single-column select yields the values themselves,
    # not one-tuples. Unpacking `for (npi,) in ...` tries to destructure each
    # NPI string and raises "too many values to unpack".
    #
    # It survived every run until now because it only ever ran against a
    # database with no NPIs in it: on an empty result the loop body never
    # executes and the bug is invisible. The first re-import is what finds it,
    # which here was the first import into the container's Postgres rather
    # than the local SQLite file.
    existing_npis = {
        npi for npi in session.exec(select(Store.npi).where(Store.npi.is_not(None))).all()
    }
    city_counts: dict[tuple[str, str], int] = {}
    created = 0
    per_state_target = max(wanted // max(len(states), 1), 1)

    for state in states:
        state_created = 0
        skip = 0
        while created < wanted and state_created < per_state_target and skip < 1000:
            try:
                sites = rd.fetch_pharmacies(fetch, state=state, limit=200, skip=skip)
            except Exception as exc:  # noqa: BLE001
                print(f"  NPPES lookup failed for {state}: {exc}", file=sys.stderr)
                break
            if not sites:
                break
            skip += 200

            for site in sites:
                if created >= wanted or state_created >= per_state_target:
                    break
                if site.npi in existing_npis:
                    continue
                key = (site.city.lower(), site.state)
                if city_counts.get(key, 0) >= per_city:
                    continue

                coords = None
                try:
                    coords = rd.geocode(fetch, site.one_line)
                except Exception:  # noqa: BLE001
                    coords = None
                time.sleep(0.3)   # the Census geocoder is not a bulk endpoint
                if coords is None:
                    continue      # a store with no coordinates cannot be searched

                latitude, longitude = coords
                # Name from the count BEFORE this branch is added: incrementing
                # first made the very first store in a city read as the second.
                nth = city_counts.get(key, 0)
                store_name = (
                    f"RxOnHand {site.city}" if nth == 0
                    else f"RxOnHand {site.city} {chr(ord('A') + nth)}"
                )
                city_counts[key] = nth + 1
                existing_npis.add(site.npi)
                session.add(
                    Store(
                        name=store_name,
                        street=site.street,
                        city=site.city,
                        state=site.state,
                        postal_code=site.postal_code,
                        latitude=latitude,
                        longitude=longitude,
                        phone=site.phone,
                        npi=site.npi,
                        source_name=site.source_name,
                    )
                )
                created += 1
                state_created += 1
                print(f"  {store_name:<30} ({latitude:.4f}, {longitude:.4f})  NPI {site.npi}")

    session.commit()
    return created


def import_drugs(session: Session, fetch=http_fetch) -> int:
    """Real products from the openFDA NDC directory.

    One product per generic. Where a recognisable brand exists it is imported
    alongside the generic, because the price gap between them is the whole
    reason the customer-facing comparison exists.
    """
    suppliers = session.exec(select(Supplier)).all()
    if not suppliers:
        suppliers = [
            Supplier(name="Meridian Wholesale", lead_time_days=4),
            Supplier(name="Keystone Pharma Supply", lead_time_days=9),
            Supplier(name="Harbor Specialty Distribution", lead_time_days=14),
        ]
        session.add_all(suppliers)
        session.commit()

    existing = {d.ndc_code for d in session.exec(select(Drug)).all()}
    created = 0

    for index, generic in enumerate(WANTED_GENERICS):
        try:
            products = rd.fetch_products(fetch, generic, limit=20)
        except Exception as exc:  # noqa: BLE001
            print(f"  openFDA lookup failed for {generic}: {exc}", file=sys.stderr)
            continue
        if not products:
            print(f"  no products found for {generic}", file=sys.stderr)
            continue

        # A drug with no strength is not dispensable; the directory has entries
        # with the field empty.
        usable = [p for p in products if p.strength] or products

        # Take the generic and, where one exists, a brand of the same thing.
        # The price gap between them is the whole reason the customer-facing
        # comparison exists, and picking whichever happened to sort first lost
        # it — three of the fifteen imported as brand-only.
        generic = next((p for p in usable if not p.brand_names), None)
        # A brand is only worth importing alongside the generic when it is the
        # same strength in the same form. Otherwise the "comparison" shown to a
        # customer is 50 ug against 88 ug, which is two prescriptions, not a
        # price difference.
        brand = None
        if generic is not None:
            brand = next(
                (p for p in usable
                 if p.brand_names and p.comparable_key == generic.comparable_key),
                None,
            )
        picks = [p for p in (generic, brand) if p is not None] or usable[:1]

        for pick in picks:
            if pick.product_ndc in existing:
                continue
            supplier = suppliers[index % len(suppliers)]
            session.add(
                Drug(
                    ndc_code=pick.product_ndc,
                    name=pick.name,
                    generic_name=pick.generic_name,
                    brand_names=pick.brand_names,
                    form=pick.dosage_form or "tablet",
                    strength=pick.strength or "",
                    requires_rx=not pick.is_otc,
                    controlled_schedule=pick.dea_schedule,
                    pharm_classes=",".join(pick.pharm_classes),
                    # openFDA publishes no price. Placeholders the seeder
                    # overwrites; real costs would come from CMS's NADAC file.
                    unit_cost=0.10,
                    unit_price=0.45,
                    supplier_id=supplier.id,
                    lead_time_days=supplier.lead_time_days,
                )
            )
            existing.add(pick.product_ndc)
            created += 1
            kind = "brand  " if pick.brand_names else "generic"
            print(f"  {kind} {pick.product_ndc:<14} {pick.name} {pick.strength} ({pick.dosage_form})")

    session.commit()
    return created


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--states", nargs="+", default=["NJ", "NY", "CT"],
        help="Two-letter codes. Branches are spread evenly across them.",
    )
    parser.add_argument("--stores", type=int, default=24)
    parser.add_argument(
        "--per-city", type=int, default=1,
        help="Branches allowed in one city. Above 1 the chain clusters.",
    )
    parser.add_argument("--skip-stores", action="store_true")
    parser.add_argument("--skip-drugs", action="store_true")
    args = parser.parse_args()

    ensure_schema()
    with Session(engine) as session:
        if not args.skip_drugs:
            print("Importing drug products from the openFDA NDC directory...")
            print(f"  {import_drugs(session)} added")
        if not args.skip_stores:
            print(f"Importing pharmacy sites from NPPES ({', '.join(args.states)})...")
            print(f"  {import_stores(session, args.states, args.stores, args.per_city)} added")

        stores = len(session.exec(select(Store)).all())
        drugs = len(session.exec(select(Drug)).all())

    print()
    print(f"Reference data: {stores} stores, {drugs} drugs.")
    print(f"Seeding will simulate roughly {stores * drugs:,} store-drug series.")
    print("Run `python -m app.seed` next. Per-store prices are set there.")


if __name__ == "__main__":
    main()
