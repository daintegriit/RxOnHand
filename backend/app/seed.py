"""Seeds a four-branch demo chain with ~14 months of simulated dispensing.

The simulation is the point: forecasting, expiry projection, the anomaly screen
and transfer suggestions all need real per-store history to be testable. Demand
is a Poisson draw around a per-store trend with a weekday shape, plus injected
situations so every module has something true to find:

  - an antibiotic surge at two branches during one winter month;
  - a prescriber leaving: a bulk levothyroxine buy at the smallest branch, followed
    by that branch's demand for it collapsing, which is how stock actually goes dead.
    A short shelf life alone never causes waste when order sizes track demand;
  - one branch deliberately run dry on amlodipine, so "nearest pharmacy with
    this in stock" returns something other than the closest store.

Run:  python -m app.seed        (drops and rebuilds the database)
"""

import random
from datetime import date, datetime, timedelta

import numpy as np
from sqlmodel import Session, SQLModel, delete, select

from app import demand
from app.core.db import engine, ensure_schema
from app.core.security import hash_password
from app.models import Customer, Drug, Prescription, Role, Store, StorePrice, Supplier, User, today
from app.services import fills as workflow
from app.services import inventory

DAYS_OF_HISTORY = 330

# The forecaster's rolling-origin backtest needs 60 days of training plus four
# 7-day folds. Below this it reports "insufficient_history" and the whole
# intelligence layer has nothing to say, so the floor is enforced rather than
# left as a footnote.
MIN_HISTORY_DAYS = 95
RNG = np.random.default_rng(20260910)
random.seed(20260910)

# name, street, city, state, zip, lat, lon, demand scale, price index
# Twelve branches across New Jersey and New York. Spread matters: a chain that
# fits inside one county never exercises the distance search, and the far
# upstate branches are deliberately outside transfer range of everything else.
STORES = [
    ("RxOnHand Clifton", "1105 Main Ave", "Clifton", "NJ", "07011", 40.8584, -74.1638, 1.00, 1.00),
    ("RxOnHand Montclair", "516 Bloomfield Ave", "Montclair", "NJ", "07042", 40.8259, -74.2090, 0.70, 1.05),
    ("RxOnHand Newark Ironbound", "284 Ferry St", "Newark", "NJ", "07105", 40.7290, -74.1500, 1.45, 0.96),
    ("RxOnHand Jersey City", "190 Christopher Columbus Dr", "Jersey City", "NJ", "07302", 40.7178, -74.0431, 1.20, 1.02),
    ("RxOnHand New Brunswick", "61 Easton Ave", "New Brunswick", "NJ", "08901", 40.4983, -74.4474, 0.85, 0.99),
    ("RxOnHand Cherry Hill", "1500 Kings Hwy N", "Cherry Hill", "NJ", "08034", 39.9348, -75.0307, 0.68, 0.98),
    ("RxOnHand Midtown", "352 W 42nd St", "New York", "NY", "10036", 40.7570, -73.9910, 1.60, 1.12),
    ("RxOnHand Park Slope", "215 Seventh Ave", "Brooklyn", "NY", "11215", 40.6673, -73.9800, 1.25, 1.07),
    ("RxOnHand Yonkers", "2500 Central Park Ave", "Yonkers", "NY", "10710", 40.9700, -73.8460, 0.90, 1.03),
    ("RxOnHand Lindenhurst", "412 S Wellwood Ave", "Lindenhurst", "NY", "11757", 40.6862, -73.3737, 0.80, 1.00),
    ("RxOnHand Albany", "1365 Central Ave", "Albany", "NY", "12205", 42.7100, -73.8300, 0.62, 0.95),
    ("RxOnHand Buffalo", "3085 Sheridan Dr", "Buffalo", "NY", "14226", 42.9790, -78.7900, 0.72, 0.93),
]

# Each entry is a dict rather than a tuple: the list grew past the point where
# positional fields were readable, and new kinds of drug keep adding fields.
# "base" is daily units at demand scale 1.0.
DRUGS = [
    {"name": "Lisinopril", "generic": "lisinopril", "brands": "Zestril, Prinivil",
     "form": "tablet", "strength": "10 mg", "cost": 0.06, "price": 0.35, "base": 34},
    {"name": "Lisinopril", "generic": "lisinopril", "brands": "Zestril, Prinivil",
     "form": "tablet", "strength": "20 mg", "cost": 0.07, "price": 0.39, "base": 18},
    {"name": "Atorvastatin", "generic": "atorvastatin calcium", "brands": "",
     "form": "tablet", "strength": "20 mg", "cost": 0.09, "price": 0.48, "base": 30},
    {"name": "Lipitor", "generic": "atorvastatin calcium", "brands": "Lipitor",
     "form": "tablet", "strength": "20 mg", "cost": 4.10, "price": 6.20, "base": 5},
    {"name": "Metformin", "generic": "metformin HCl", "brands": "Glucophage",
     "form": "tablet", "strength": "500 mg", "cost": 0.05, "price": 0.28, "base": 44},
    {"name": "Levothyroxine", "generic": "levothyroxine sodium", "brands": "Synthroid, Levoxyl",
     "form": "tablet", "strength": "50 mcg", "cost": 0.11, "price": 0.52, "base": 24},
    {"name": "Amlodipine", "generic": "amlodipine besylate", "brands": "Norvasc",
     "form": "tablet", "strength": "5 mg", "cost": 0.07, "price": 0.31, "base": 21},
    {"name": "Amoxicillin", "generic": "amoxicillin", "brands": "Amoxil",
     "form": "capsule", "strength": "500 mg", "cost": 0.14, "price": 0.62, "base": 15},
    {"name": "Albuterol HFA", "generic": "albuterol sulfate", "brands": "ProAir, Ventolin",
     "form": "inhaler", "strength": "90 mcg", "cost": 18.40, "price": 44.00, "base": 3},
    {"name": "Sertraline", "generic": "sertraline HCl", "brands": "Zoloft",
     "form": "tablet", "strength": "50 mg", "cost": 0.08, "price": 0.40, "base": 18},
    {"name": "Prednisone", "generic": "prednisone", "brands": "Deltasone",
     "form": "tablet", "strength": "20 mg", "cost": 0.06, "price": 0.33, "base": 9},
    {"name": "Apixaban", "generic": "apixaban", "brands": "Eliquis",
     "form": "tablet", "strength": "5 mg", "cost": 7.80, "price": 16.50, "base": 8},
    {"name": "Oxycodone", "generic": "oxycodone HCl", "brands": "Roxicodone",
     "form": "tablet", "strength": "5 mg", "schedule": "CII", "cost": 0.22, "price": 0.95, "base": 7},
    {"name": "Alprazolam", "generic": "alprazolam", "brands": "Xanax",
     "form": "tablet", "strength": "0.5 mg", "schedule": "CIV", "cost": 0.10, "price": 0.55, "base": 6},
    {"name": "Insulin glargine", "generic": "insulin glargine", "brands": "Lantus, Basaglar",
     "form": "solution", "strength": "100 U/mL", "cost": 32.00, "price": 78.00, "base": 2},
    {"name": "Ondansetron", "generic": "ondansetron", "brands": "Zofran",
     "form": "tablet", "strength": "4 mg", "cost": 0.13, "price": 0.58, "base": 4},
    {"name": "Ibuprofen", "generic": "ibuprofen", "brands": "Advil, Motrin",
     "form": "tablet", "strength": "200 mg", "rx": False, "cost": 0.03, "price": 0.14, "base": 13},
]

FIRST_NAMES = "Ana Marcus Priya Dev Lena Omar Grace Tobias Ruth Ivan Noor Celia Hugo Mei Sam Nadia Felix Rosa Ken Amara".split()
LAST_NAMES = "Alvarez Bennett Chowdhury Duarte Egan Ferraro Gupta Halvorsen Ibrahim Jansen Kowalski Lindqvist Moreau Nakamura Oyelaran Petrov Quintero Rasmussen Silva Tanaka".split()
PRESCRIBERS = ["Dr. E. Laghari", "Dr. M. Okonjo", "Dr. S. Brenner", "Dr. T. Alvarado", "Dr. R. Whitfield"]

DOW_SHAPE = np.array([1.15, 1.05, 1.0, 1.0, 1.10, 0.75, 0.35])  # Mon..Sun

# The prescriber who wrote most of one branch's levothyroxine retires. A bulk lot
# lands first, then the demand behind it evaporates: dead stock with a real cause.
DEAD_STOCK_DRUG = "Levothyroxine"
DEAD_STOCK_STORE_INDEX = 5          # Cherry Hill, a small branch
# Fractions of the run, not fixed offsets from the default length: with a
# shorter --days these would otherwise land past the end and the scenario
# would silently never happen.
BULK_BUY_FRACTION = 0.77
COLLAPSE_FRACTION = 0.82
BULK_BUY_UNITS = 1400
BULK_BUY_SHELF_LIFE = 155           # expires ~80 days out, inside the alert window
COLLAPSE_FACTOR = 0.08


# Reference data (stores, drugs, suppliers) can come from app.import_reference,
# which pulls real pharmacy sites from NPPES and real products from the openFDA
# NDC directory. Everything else here is simulated on top of it.
REFERENCE_TABLES = {"store", "drug", "supplier", "storeprice"}


def wipe(session: Session, keep_reference: bool = False) -> None:
    """Clear the database. With keep_reference, imported stores and drugs
    survive and only the simulated history is thrown away — so a reseed does
    not require re-running the importers, which are slow and rate-limited."""
    for table in reversed(SQLModel.metadata.sorted_tables):
        if keep_reference and table.name in REFERENCE_TABLES:
            continue
        session.exec(delete(table))
    session.commit()


def seed(days: int = DAYS_OF_HISTORY) -> None:
    ensure_schema()
    with Session(engine) as session:
        imported_stores = session.exec(select(Store)).all()
        imported_drugs = session.exec(select(Drug)).all()
        using_reference = bool(imported_stores and imported_drugs)

        wipe(session, keep_reference=using_reference)
        as_of = today()
        start = as_of - timedelta(days=days)
        bulk_buy_offset = int(days * BULK_BUY_FRACTION)
        collapse_offset = int(days * COLLAPSE_FRACTION)

        if using_reference:
            # Real sites and real products. NPPES knows where a pharmacy is,
            # not how busy it is, and the NDC directory knows what a product
            # is, not how fast it moves — app.demand supplies both, derived
            # from the record so a reseed reproduces the same chain.
            stores = sorted(imported_stores, key=lambda s: s.id)
            scale = {s.id: demand.store_scale(s) for s in stores}
            price_index = {s.id: demand.price_index(s) for s in stores}
        else:
            stores = []
            for name, street, city, state, zipcode, lat, lon, _scale, _price in STORES:
                store = Store(
                    name=name, street=street, city=city, state=state, postal_code=zipcode,
                    latitude=lat, longitude=lon,
                    phone=f"631-555-{random.randint(1000, 9999)}",
                )
                session.add(store)
                stores.append(store)
            session.commit()
            scale = {s.id: spec[7] for s, spec in zip(stores, STORES)}
            price_index = {s.id: spec[8] for s, spec in zip(stores, STORES)}

        if not stores:
            raise SystemExit("No stores to seed. Run `python -m app.import_reference` first.")

        def nth_store(index: int):
            """Scenarios below name particular branches. With imported data the
            chain can be any size, so wrap rather than index past the end."""
            return stores[index % len(stores)]

        session.add_all(
            [
                User(email="pharmacist@rxonhand.local", full_name="Dana Okafor, PharmD",
                     hashed_password=hash_password("pharmacy123"), role=Role.PHARMACIST,
                     store_id=nth_store(0).id),
                User(email="tech@rxonhand.local", full_name="Riley Sun",
                     hashed_password=hash_password("pharmacy123"), role=Role.TECHNICIAN,
                     store_id=nth_store(0).id),
                User(email="manager@rxonhand.local", full_name="Ade Balogun",
                     hashed_password=hash_password("pharmacy123"), role=Role.ADMIN,
                     store_id=nth_store(2).id),
            ]
        )

        if using_reference:
            drugs = sorted(imported_drugs, key=lambda d: d.id)
            suppliers = session.exec(select(Supplier)).all()
            # The importer leaves placeholder prices; openFDA publishes none.
            for drug in drugs:
                drug.unit_cost, drug.unit_price = demand.costs(drug)
                session.add(drug)
            session.commit()
            base_units = {d.id: demand.base_daily_units(d) for d in drugs}
        else:
            suppliers = [
                Supplier(name="Meridian Wholesale", contact_email="orders@meridian.example", lead_time_days=4),
                Supplier(name="Keystone Pharma Supply", contact_email="desk@keystone.example", lead_time_days=9),
                Supplier(name="Harbor Specialty Distribution", contact_email="cs@harbor.example", lead_time_days=14),
            ]
            session.add_all(suppliers)
            session.commit()

            drugs = []
            for i, spec in enumerate(DRUGS):
                supplier = suppliers[i % len(suppliers)]
                drug = Drug(
                    ndc_code=f"{50090 + i:05d}-{100 + i:03d}-{i % 9 + 1:02d}",
                    name=spec["name"], generic_name=spec["generic"],
                    brand_names=spec.get("brands", ""),
                    form=spec["form"], strength=spec["strength"],
                    requires_rx=spec.get("rx", True),
                    controlled_schedule=spec.get("schedule"),
                    unit_cost=spec["cost"], unit_price=spec["price"],
                    supplier_id=supplier.id, lead_time_days=supplier.lead_time_days,
                )
                session.add(drug)
                drugs.append(drug)
            session.commit()
            base_units = {d.id: spec["base"] for d, spec in zip(drugs, DRUGS)}

        # Per-store cash prices, so the customer-facing comparison isn't cosmetic.
        session.exec(delete(StorePrice))
        for store in stores:
            for drug in drugs:
                session.add(
                    StorePrice(
                        store_id=store.id,
                        drug_id=drug.id,
                        unit_price=round(drug.unit_price * price_index[store.id], 2),
                    )
                )
        session.commit()

        customers = [
            Customer(
                first_name=random.choice(FIRST_NAMES),
                last_name=random.choice(LAST_NAMES),
                date_of_birth=date(random.randint(1940, 2005), random.randint(1, 12), random.randint(1, 28)),
                phone=f"631-555-{random.randint(1000, 9999)}",
                allergies=random.choice([None, None, None, "penicillin", "sulfa drugs", "latex"]),
                insurance_provider=random.choice(["Aetna", "UnitedHealth", "Medicare Part D", "Cigna", None]),
            )
            for _ in range(120)
        ]
        session.add_all(customers)
        session.commit()

        for customer in random.sample(customers, 80):
            drug = random.choice(drugs)
            session.add(
                Prescription(
                    customer_id=customer.id, drug_id=drug.id,
                    prescriber_name=random.choice(PRESCRIBERS),
                    quantity_per_fill=random.choice([30, 60, 90]),
                    days_supply=random.choice([30, 60, 90]),
                    refills_remaining=random.randint(0, 5),
                    directions="Take one tablet by mouth daily.",
                )
            )
        session.commit()

        customer_ids = [c.id for c in customers]
        stock: dict[tuple[int, int], int] = {}  # in-memory mirror, avoids a query per iteration
        dry_store = nth_store(1).id
        dry_drug = next((d.id for d in drugs if "amlodipine" in d.generic_name.lower()), None)

        for offset in range(days):
            day = start + timedelta(days=offset)
            stamp = datetime.combine(day, datetime.min.time()) + timedelta(hours=random.randint(9, 18))
            growth = 1 + 0.12 * (offset / days)

            for store in stores:
                for drug in drugs:
                    expected = base_units[drug.id] * scale[store.id] * growth * DOW_SHAPE[day.weekday()]
                    if "amoxicillin" in drug.generic_name.lower() and int(days * 0.72) <= offset < int(days * 0.82) and store.id in (nth_store(0).id, nth_store(2).id):
                        expected *= 3.2

                    dead_stock_case = (
                        DEAD_STOCK_DRUG.lower() in drug.generic_name.lower()
                        and store.id == nth_store(DEAD_STOCK_STORE_INDEX).id
                    )
                    if dead_stock_case and offset >= collapse_offset:
                        expected *= COLLAPSE_FACTOR
                    if dead_stock_case and offset == bulk_buy_offset:
                        inventory.receive_stock(
                            session, store_id=store.id, drug_id=drug.id,
                            lot_number=f"BULK{day.strftime('%y%m')}",
                            quantity=BULK_BUY_UNITS,
                            expiry_date=day + timedelta(days=BULK_BUY_SHELF_LIFE),
                            unit_cost=drug.unit_cost, occurred_at=stamp,
                        )
                        stock[(store.id, drug.id)] = stock.get((store.id, drug.id), 0) + BULK_BUY_UNITS
                    units = int(RNG.poisson(max(expected, 0.05)))

                    key = (store.id, drug.id)
                    held = stock.get(key, 0)
                    starving_branch = (
                        dry_drug is not None
                        and key == (dry_store, dry_drug)
                        and offset > days - 25
                    )

                    if held < units + expected * 8 and not starving_branch:
                        order = int(max(expected * 40, 30))
                        shelf_life = 110 if "insulin" in drug.generic_name.lower() else random.randint(300, 730)
                        inventory.receive_stock(
                            session, store_id=store.id, drug_id=drug.id,
                            lot_number=f"{drug.name[:3].upper()}{day.strftime('%y%m')}{random.randint(100, 999)}",
                            quantity=order, expiry_date=day + timedelta(days=shelf_life),
                            unit_cost=drug.unit_cost, occurred_at=stamp,
                        )
                        stock[key] = held + order

                    if units <= 0:
                        continue
                    try:
                        inventory.dispense(
                            session, store_id=store.id, drug_id=drug.id, quantity=units,
                            customer_id=random.choice(customer_ids), occurred_at=stamp,
                        )
                        stock[key] = stock.get(key, 0) - units
                    except inventory.InsufficientStock:
                        stock[key] = 0
            session.commit()

        # Leave realistic work on the counter so the queue isn't empty on first login.
        scripts = session.exec(select(Prescription).where(Prescription.is_active == True)).all()  # noqa: E712
        staff = session.exec(select(User)).all()
        tech = next(u for u in staff if u.role == Role.TECHNICIAN)
        pharmacist = next(u for u in staff if u.role == Role.PHARMACIST)
        home_store = nth_store(0).id
        queued = 0

        for script in random.sample(scripts, min(9, len(scripts))):
            try:
                fill = workflow.create_fill(
                    session, store_id=home_store, customer_id=script.customer_id,
                    prescription_id=script.id, user_id=tech.id,
                )
                session.commit()
            except workflow.FillError:
                continue
            queued += 1

            # Spread them across the workflow: some waiting, some pulled, some ready.
            stage = queued % 3
            if stage in (1, 2):
                workflow.pull_stock(session, fill, user_id=tech.id)
                session.commit()
            if stage == 2 and fill.status.value == "awaiting_verification":
                workflow.verify(session, fill, pharmacist=pharmacist)
                session.commit()
            if offset and offset % 50 == 0:
                print(f"    ...{offset}/{days} days", flush=True)

        totals = {s.name: sum(v for (sid, _), v in stock.items() if sid == s.id) for s in stores}
        print("Seeded RxOnHand demo chain")
        states = sorted({s.state for s in stores})
        print(f"  stores     {len(stores)} across {', '.join(states)}")
        print(f"  drugs      {len(drugs)}")
        print(f"  customers  {len(customers)}")
        print(f"  history    {days} days ending {as_of.isoformat()}")
        for name, units in totals.items():
            print(f"    {name:<28} {units:>7,} units on hand")
        print(f"  queue      {queued} fills waiting at {nth_store(0).name}")
        print("  logins     pharmacist@ / tech@ / manager@rxonhand.local  (password: pharmacy123)")


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Simulate dispensing history.")
    parser.add_argument(
        "--days", type=int, default=DAYS_OF_HISTORY,
        help=(
            f"Days of history to simulate (minimum {MIN_HISTORY_DAYS}). "
            "Seeding cost is stores x drugs x days, so a larger chain is "
            "worth trading against a shorter history."
        ),
    )
    args = parser.parse_args()
    if args.days < MIN_HISTORY_DAYS:
        raise SystemExit(
            f"--days must be at least {MIN_HISTORY_DAYS}: below that the "
            "forecaster cannot backtest and reports no result at all."
        )
    seed(days=args.days)


if __name__ == "__main__":
    main()
