"""Customer-facing lookups. No authentication, so treat every response as published.

Three rules shape this file:

1. No exact counts. A customer needs to know whether it is worth driving over,
   not how deep the shelf is. Exact quantities are competitive information and
   they invite stockpiling during a shortage.
2. No controlled-substance availability by location, ever. Publishing which
   branch is holding CII stock is a robbery and diversion risk. The endpoint
   returns "call the pharmacy" for those and says why.
3. No customer identifiers. Nothing here touches the Customer table. A person
   checking a price is not a patient record.
"""

from datetime import UTC, datetime, date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlmodel import Session, select

from app.core.config import settings
from app.core.db import get_session
from app.models import Drug, Store, today
from app.services import inventory
from app.services.geo import bounding_box, haversine_miles
from app.services.ratelimit import build_limiter, client_identity

router = APIRouter(prefix="/api/public", tags=["public"])

TYPICAL_FILL_UNITS = 30
MAX_RADIUS_MILES = 250.0

# Which half of the demonstration a caller is looking at.
#
#   rxonhand — an invented chain with invented stock and invented prices. Names
#             no real business, so it can show the whole product: availability
#             by branch, cash price per unit, nearest branch holding it.
#   real    — the public data that actually exists. Real pharmacy names from
#             NPPES, real addresses and phone numbers, and the CMS NADAC
#             acquisition cost. No availability, because no pharmacy publishes
#             its stock; no opening hours, because NPPES does not carry them.
#
# The split is not cosmetic and the two modes are not the same page in
# different clothes. Real mode drops every field this system invented, which
# is the point: once a card carries a real pharmacy's name, "in stock" and
# "$1.09 per unit" stop being demo data and become statements about that
# business that nothing supports. What is left is still useful -- it is what
# a pharmacy locator shows -- and all of it is true.
DATA_MODES = ("rxonhand", "real")


def resolve_mode(data_mode: str) -> str:
    """Anything unrecognised falls back to the invented chain.

    Defaulting the other way would mean a typo in a query string silently
    promotes invented numbers onto real pharmacy names.
    """
    return data_mode if data_mode in DATA_MODES else "rxonhand"


def from_the_registry(store: Store) -> bool:
    """True when this store came from NPPES rather than the seeder.

    Real mode shows these and nothing else. The first version fell back to the
    invented chain name when a store had no provenance, which put seeded
    branches -- invented addresses, 555 phone numbers -- into a list labelled
    "Real data" alongside genuine ones, with nothing to tell them apart. A
    fallback that quietly downgrades is worse here than an empty list: an
    empty list says we have no real pharmacies for you, which is true and
    checkable.
    """
    return bool(store.npi and store.source_name)


def store_identity(store: Store, mode: str) -> dict:
    """Name, address and contact, with only what that mode can stand behind."""
    identity = {
        "store_id": store.id,
        "address": f"{store.street}, {store.city}, {store.state} {store.postal_code}",
        "phone": store.phone,
    }
    if mode == "real":
        # source_name is the operator as NPPES has it. Until now it was held
        # purely as provenance and never rendered. Callers filter on
        # from_the_registry() first, so there is no fallback to reach.
        identity["name"] = store.source_name
        # hours_note is a seeded default, the same string on every store. It
        # is harmless above an invented chain and a fabricated fact about a
        # named business, so it does not cross over.
        identity["hours"] = None
    else:
        identity["name"] = store.name
        identity["hours"] = store.hours_note
    return identity


def acquisition_price(drug: Drug) -> dict | None:
    """The NADAC figure, labelled as what it is or not shown at all."""
    if drug.nadac_per_unit is None:
        return None
    return {
        "per_unit": round(drug.nadac_per_unit, 4),
        "pricing_unit": drug.nadac_pricing_unit or "EA",
        "effective": drug.nadac_effective,
        "basis": (
            "National average of what pharmacies pay per unit (CMS NADAC). "
            "Not a retail price: what you are charged includes a dispensing "
            "fee and varies by pharmacy and insurer."
        ),
        "source": "CMS National Average Drug Acquisition Cost (NADAC)",
    }

# Shared across workers when REDIS_URL is set, per-process otherwise.
# See services/ratelimit.py for why the caller's identity is not just
# request.client.host once there is a load balancer in front.
_limiter = build_limiter(settings.redis_url)


def rate_limit(request: Request) -> None:
    caller = client_identity(request, settings.trusted_proxy_hops)
    if not _limiter.hit(caller, settings.public_rate_limit):
        raise HTTPException(
            status_code=429,
            detail="Too many lookups. Wait a minute and try again.",
            headers={"Retry-After": "60"},
        )


def catalog_matches(session: Session, q: str, limit: int = 10) -> list[Drug]:
    """Match on trade name as well as generic: nobody reads \"atorvastatin calcium\"
    off their bottle. Extracted from the route so it can be tested directly."""
    like = f"%{q}%"
    return session.exec(
        select(Drug)
        .where(Drug.is_active == True)  # noqa: E712
        .where(
            Drug.name.ilike(like)
            | Drug.generic_name.ilike(like)
            | Drug.brand_names.ilike(like)
        )
        .order_by(Drug.name, Drug.strength)
        .limit(limit)
    ).all()


def availability_bucket(units: int) -> str:
    if units >= TYPICAL_FILL_UNITS * 3:
        return "in_stock"
    if units > 0:
        return "limited"
    return "out_of_stock"


@router.get("/network")
def network(
    data_mode: str = Query(default="rxonhand", description="rxonhand | real"),
    session: Session = Depends(get_session),
    _: None = Depends(rate_limit),
):
    """The chain's shape: where the counters are, and how much it tracks.

    Coordinates only, no names. The customer page draws these as a map behind
    the search, so a visitor sees the real network before they type anything.
    A pharmacy's street address is public information -- it is on the door --
    and nothing here says what any of them holds.

    Counts are of the catalogue, not of stock. How many products the chain
    lists is a fact about the chain; how many units sit on a shelf is not.
    """
    mode = resolve_mode(data_mode)
    stores = session.exec(select(Store).where(Store.is_active == True)).all()  # noqa: E712
    if mode == "real":
        stores = [s for s in stores if from_the_registry(s)]

    drugs = session.exec(select(Drug).where(Drug.is_active == True)).all()  # noqa: E712
    priced = [d for d in drugs if d.nadac_per_unit is not None]

    return {
        "data_mode": mode,
        "pharmacies": len(stores),
        "states": sorted({s.state for s in stores}),
        "medications": len(drugs),
        "medications_priced": len(priced),
        "points": [
            {"lat": round(s.latitude, 4), "lon": round(s.longitude, 4)} for s in stores
        ],
    }


@router.get("/drugs")
def search_catalog(
    q: str = Query(min_length=2, description="Brand or generic name"),
    limit: int = Query(default=10, le=25),
    session: Session = Depends(get_session),
    _: None = Depends(rate_limit),
):
    """Name lookup only. Stock lives behind /availability so location is explicit."""
    return [
        {
            "drug_id": d.id,
            "name": d.name,
            "generic_name": d.generic_name,
            "brand_names": d.brand_names,
            "strength": d.strength,
            "form": d.form,
            "prescription_required": d.requires_rx,
            "controlled": bool(d.controlled_schedule),
        }
        for d in catalog_matches(session, q, limit)
    ]


@router.get("/availability")
def availability(
    drug_id: int,
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_miles: float = Query(default=50.0, gt=0, le=MAX_RADIUS_MILES),
    limit: int = Query(default=10, le=25),
    data_mode: str = Query(default="rxonhand", description="rxonhand | real"),
    session: Session = Depends(get_session),
    _: None = Depends(rate_limit),
):
    """Which nearby pharmacies have this, roughly how much, and what it costs.

    In real mode the first half of that sentence goes away. See DATA_MODES.
    """
    mode = resolve_mode(data_mode)
    drug = session.get(Drug, drug_id)
    if drug is None or not drug.is_active:
        raise HTTPException(status_code=404, detail="We don't carry that item.")

    min_lat, max_lat, min_lon, max_lon = bounding_box(latitude, longitude, radius_miles)
    nearby = session.exec(
        select(Store).where(
            Store.is_active == True,  # noqa: E712
            Store.latitude.between(min_lat, max_lat),
            Store.longitude.between(min_lon, max_lon),
        )
    ).all()

    stock_by_store = inventory.on_hand_by_store(session, drug_id)
    controlled = bool(drug.controlled_schedule)

    results = []
    withheld = 0
    for store in nearby:
        distance = haversine_miles(latitude, longitude, store.latitude, store.longitude)
        if distance > radius_miles:
            continue
        if mode == "real" and not from_the_registry(store):
            # A seeded branch has an invented address and a 555 number. It can
            # appear under the invented chain and nowhere near the word "real".
            withheld += 1
            continue
        entry = store_identity(store, mode)
        entry["distance_miles"] = round(distance, 1)

        if mode == "real":
            # Said plainly rather than left blank. A card that lists a real
            # pharmacy and has a gap where availability goes invites the
            # reader to fill it in themselves.
            entry["availability"] = "unpublished"
            entry["availability_note"] = (
                "No pharmacy publishes live stock. Call to check before you go."
            )
        else:
            # The invented chain: a per-store price either way, and stock
            # unless the drug is controlled.
            entry["price"] = round(inventory.price_for(session, drug_id, store.id), 2)
            entry["price_basis"] = "cash price per unit before insurance"
            if controlled:
                entry["availability"] = "call_store"
                entry["availability_note"] = (
                    "Stock for controlled medications isn't published. "
                    "Call the pharmacy to check."
                )
            else:
                entry["availability"] = availability_bucket(stock_by_store.get(store.id, 0))

        results.append(entry)

    results.sort(key=lambda r: r["distance_miles"])
    in_stock_nearby = [r for r in results if r.get("availability") == "in_stock"]

    return {
        "drug": {
            "drug_id": drug.id,
            "name": drug.name,
            "generic_name": drug.generic_name,
            "brand_names": drug.brand_names,
            "strength": drug.strength,
            "form": drug.form,
            "prescription_required": drug.requires_rx,
            "controlled": controlled,
        },
        "as_of": datetime.now(UTC).isoformat(),
        "data_mode": mode,
        "searched_radius_miles": radius_miles,
        # Nothing is "nearest in stock" when stock is not published, and a
        # null here is what tells the page not to draw that line.
        "nearest_in_stock": in_stock_nearby[0] if in_stock_nearby else None,
        "acquisition_cost": acquisition_price(drug) if mode == "real" else None,
        # Said out loud so an empty list reads as "we have no registry data
        # here" rather than "no pharmacy near you carries this".
        "demo_stores_hidden": withheld if mode == "real" else 0,
        "stores": results[:limit],
        "disclaimer": (
            "No pharmacy publishes live stock, so this cannot tell you whether an item is "
            "on the shelf. Call before you go, and bring a valid prescription for "
            "prescription-only items."
            if mode == "real"
            else "Stock changes through the day. Call ahead to have an item held, and bring a "
            "valid prescription for prescription-only items."
        ),
    }


@router.get("/stores")
def nearby_stores(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_miles: float = Query(default=75.0, gt=0, le=MAX_RADIUS_MILES),
    data_mode: str = Query(default="rxonhand", description="rxonhand | real"),
    session: Session = Depends(get_session),
    _: None = Depends(rate_limit),
):
    mode = resolve_mode(data_mode)
    stores = session.exec(select(Store).where(Store.is_active == True)).all()  # noqa: E712
    out = []
    for store in stores:
        distance = haversine_miles(latitude, longitude, store.latitude, store.longitude)
        if distance <= radius_miles:
            if mode == "real" and not from_the_registry(store):
                continue
            entry = store_identity(store, mode)
            entry["latitude"] = store.latitude
            entry["longitude"] = store.longitude
            entry["distance_miles"] = round(distance, 1)
            out.append(entry)
    out.sort(key=lambda s: s["distance_miles"])
    return {"as_of": today().isoformat(), "data_mode": mode, "stores": out}
