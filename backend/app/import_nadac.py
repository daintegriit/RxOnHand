"""Import real acquisition costs from the CMS NADAC weekly file.

    python -m app.import_nadac                      # fetch the latest week
    python -m app.import_nadac --file nadac.csv     # a file already downloaded

NADAC is the National Average Drug Acquisition Cost: CMS surveys retail
pharmacies and publishes, weekly, what they actually pay per unit for each
NDC. It is public, free, current, and it is the only real price this project
has access to.

It is an ACQUISITION cost. A pharmacy's cash price is this plus a dispensing
fee plus margin, and it moves with the store, the insurer and the discount
card. Nothing downstream may present it as "the price at this pharmacy" --
that would swap one false claim about a real business for another, this one
carrying a citation. The pricing unit and the effective week are imported
alongside the number so the screen can say precisely what it is showing.

Drugs CMS does not price keep nadac_per_unit NULL. Null means "not published",
which is a real state; zero would mean the drug is free.
"""

from __future__ import annotations

import argparse
import csv
import io
import sys

from sqlmodel import Session, select

from app.core.db import engine, ensure_schema
from app.models import Drug
from app.services.ndc import normalize_ndc
from app.services.reference_data import costs_by_product, parse_acquisition_costs

# The weekly file. CMS names it by its publication date, and the undated
# "latest" alias is what a scheduled import should follow.
NADAC_LATEST = (
    "https://download.medicaid.gov/data/"
    "nadac-national-average-drug-acquisition-cost.csv"
)


def read_csv(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


def download(url: str, timeout: float = 120.0) -> str:
    import httpx

    response = httpx.get(url, timeout=timeout, follow_redirects=True)
    response.raise_for_status()
    return response.text


def apply_costs(session: Session, rows: list[dict[str, str]]) -> dict[str, int]:
    costs = parse_acquisition_costs(rows)
    indexed = costs_by_product(costs)

    matched = 0
    drugs = session.exec(select(Drug)).all()
    for drug in drugs:
        key = normalize_ndc(drug.ndc_code)
        cost = indexed.get(key) if key else None
        if cost is None:
            continue
        drug.nadac_per_unit = cost.per_unit
        drug.nadac_pricing_unit = cost.pricing_unit
        drug.nadac_effective = cost.effective_date
        session.add(drug)
        matched += 1

    session.commit()
    return {
        "rows": len(rows),
        "priced_ndcs": len(indexed),
        "drugs": len(drugs),
        "matched": matched,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", help="A NADAC CSV already on disk.")
    parser.add_argument("--url", default=NADAC_LATEST, help="Override the source URL.")
    args = parser.parse_args()

    ensure_schema()

    if args.file:
        with open(args.file, encoding="utf-8-sig") as handle:
            rows = read_csv(handle.read())
        source = args.file
    else:
        print(f"Downloading {args.url} ...")
        try:
            rows = read_csv(download(args.url))
        except Exception as exc:  # noqa: BLE001 - the reason matters more than the type
            print(f"Could not fetch the NADAC file: {exc}", file=sys.stderr)
            print(
                "Download it from medicaid.gov and pass --file instead.",
                file=sys.stderr,
            )
            return 1
        source = args.url

    with Session(engine) as session:
        try:
            stats = apply_costs(session, rows)
        except ValueError as exc:
            # A reformatted file, not a transport failure. Say which.
            print(f"The NADAC file was not in the expected shape: {exc}", file=sys.stderr)
            return 1

    print(f"\nNADAC from {source}")
    print(f"  {stats['rows']:,} rows read")
    print(f"  {stats['priced_ndcs']:,} distinct products priced")
    print(f"  {stats['matched']} of {stats['drugs']} drugs in the catalogue matched")
    if stats["matched"] < stats["drugs"]:
        # Not a failure. NADAC covers what the retail survey reaches, and a
        # drug it does not price shows no price rather than a guessed one.
        print(f"  {stats['drugs'] - stats['matched']} have no published NADAC and show no price")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
