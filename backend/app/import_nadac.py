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
from datetime import date

from sqlmodel import Session, select

from app.core.db import engine, ensure_schema
from app.models import Drug, today
from app.services.ndc import normalize_ndc
from app.services.reference_data import costs_by_product, parse_acquisition_costs

# There is no undated "latest" alias. CMS names each weekly file by its
# publication date -- nadac-...-09-23-2026.csv -- and the dataset's catalogue
# entry is what moves to point at the newest one. So the URL is discovered
# rather than constructed: a hardcoded date rots in a week, and a guessed
# alias 404s, which is how this import failed the first time it ran.
#
# The catalogue is DKAN. Search gives the dataset for a year, the metastore
# gives that dataset's distributions, and a distribution carries the dated
# downloadURL.
METASTORE_SEARCH = "https://data.medicaid.gov/api/1/search"
METASTORE_DATASET = "https://data.medicaid.gov/api/1/metastore/schemas/dataset/items/{identifier}"

# NADAC datasets are published one per calendar year.
DATASET_TITLE = "NADAC (National Average Drug Acquisition Cost)"


def read_csv(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


def download(url: str, timeout: float = 180.0) -> str:
    import httpx

    response = httpx.get(url, timeout=timeout, follow_redirects=True)
    response.raise_for_status()
    return response.text


def get_json(url: str, params: dict | None = None, timeout: float = 60.0) -> dict:
    import httpx

    response = httpx.get(url, params=params, timeout=timeout, follow_redirects=True)
    response.raise_for_status()
    return response.json()


def search_results(payload: dict) -> list[dict]:
    """DKAN returns `results` as a dict keyed by identifier, or as a list."""
    results = payload.get("results")
    if isinstance(results, dict):
        return list(results.values())
    if isinstance(results, list):
        return results
    return []


def pick_dataset(results: list[dict], year: int) -> str | None:
    """The identifier of the NADAC dataset for one year.

    Matched on the title rather than taken from position one, because the
    search also returns the NADAC comparison file and the per-year datasets
    for every other year.
    """
    for item in results:
        title = str(item.get("title") or "")
        if DATASET_TITLE in title and str(year) in title:
            identifier = item.get("identifier") or item.get("id")
            if identifier:
                return str(identifier)
    return None


def pick_csv_url(dataset: dict) -> str | None:
    """The dated CSV out of a dataset's distributions."""
    for distribution in dataset.get("distribution") or []:
        data = distribution.get("data") or distribution
        url = data.get("downloadURL") or data.get("accessURL")
        media = str(data.get("mediaType") or data.get("format") or "").lower()
        if url and ("csv" in media or str(url).lower().endswith(".csv")):
            return str(url)
    return None


def discover_latest_url(year: int) -> str:
    """Find this year's NADAC CSV, falling back to last year's.

    The fallback is for the first weeks of January, when the new year's
    dataset may not be published yet. Importing last year's final week is a
    far better answer than importing nothing, and the effective date travels
    with every row so the screen still says which week it is showing.
    """
    tried = []
    for candidate in (year, year - 1):
        payload = get_json(
            METASTORE_SEARCH,
            {"fulltext": f"{DATASET_TITLE} {candidate}", "page-size": "20"},
        )
        identifier = pick_dataset(search_results(payload), candidate)
        tried.append(candidate)
        if identifier is None:
            continue
        dataset = get_json(
            METASTORE_DATASET.format(identifier=identifier),
            {"show_reference_ids": "true"},
        )
        url = pick_csv_url(dataset)
        if url:
            return url

    raise LookupError(
        f"No NADAC CSV distribution found in the CMS catalogue for {tried}. "
        "The catalogue may have been restructured; download the weekly file "
        "from medicaid.gov and pass --file."
    )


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
    parser.add_argument("--url", help="A specific weekly CSV, instead of discovering one.")
    parser.add_argument(
        "--year", type=int, default=today().year,
        help="Which year's NADAC dataset to look for. Defaults to this year.",
    )
    args = parser.parse_args()

    ensure_schema()

    if args.file:
        with open(args.file, encoding="utf-8-sig") as handle:
            rows = read_csv(handle.read())
        source = args.file
    else:
        url = args.url
        if url is None:
            print("Finding this week's NADAC file in the CMS catalogue ...")
            try:
                url = discover_latest_url(args.year)
            except Exception as exc:  # noqa: BLE001 - the reason matters more than the type
                print(f"Could not find the NADAC file: {exc}", file=sys.stderr)
                print(
                    "Download the weekly CSV from "
                    "https://data.medicaid.gov and pass --file instead.",
                    file=sys.stderr,
                )
                return 1

        print(f"Downloading {url} ...")
        try:
            rows = read_csv(download(url))
        except Exception as exc:  # noqa: BLE001
            print(f"Could not fetch the NADAC file: {exc}", file=sys.stderr)
            print("Download it from medicaid.gov and pass --file instead.", file=sys.stderr)
            return 1
        source = url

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
