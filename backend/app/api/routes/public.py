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
from app.models import Drug, Store
from app.services import inventory
from app.services.geo import bounding_box, haversine_miles
from app.services.ratelimit import build_limiter, client_identity

router = APIRouter(prefix="/api/public", tags=["public"])

TYPICAL_FILL_UNITS = 30
MAX_RADIUS_MILES = 250.0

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
    session: Session = Depends(get_session),
    _: None = Depends(rate_limit),
):
    """Which nearby pharmacies have this, roughly how much, and what it costs."""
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
    for store in nearby:
        distance = haversine_miles(latitude, longitude, store.latitude, store.longitude)
        if distance > radius_miles:
            continue
        units = stock_by_store.get(store.id, 0)
        entry = {
            "store_id": store.id,
            "name": store.name,
            "address": f"{store.street}, {store.city}, {store.state} {store.postal_code}",
            "phone": store.phone,
            "hours": store.hours_note,
            "distance_miles": round(distance, 1),
            "price": round(inventory.price_for(session, drug_id, store.id), 2),
            "price_basis": "cash price per unit before insurance",
        }
        if controlled:
            entry["availability"] = "call_store"
            entry["availability_note"] = (
                "Stock for controlled medications isn't published. Call the pharmacy to check."
            )
        else:
            entry["availability"] = availability_bucket(units)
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
        "searched_radius_miles": radius_miles,
        "nearest_in_stock": in_stock_nearby[0] if in_stock_nearby else None,
        "stores": results[:limit],
        "disclaimer": (
            "Stock changes through the day. Call ahead to have an item held, and bring a valid "
            "prescription for prescription-only items."
        ),
    }


@router.get("/stores")
def nearby_stores(
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    radius_miles: float = Query(default=75.0, gt=0, le=MAX_RADIUS_MILES),
    session: Session = Depends(get_session),
    _: None = Depends(rate_limit),
):
    stores = session.exec(select(Store).where(Store.is_active == True)).all()  # noqa: E712
    out = []
    for store in stores:
        distance = haversine_miles(latitude, longitude, store.latitude, store.longitude)
        if distance <= radius_miles:
            out.append(
                {
                    "store_id": store.id,
                    "name": store.name,
                    "address": f"{store.street}, {store.city}, {store.state} {store.postal_code}",
                    "phone": store.phone,
                    "hours": store.hours_note,
                    "latitude": store.latitude,
                    "longitude": store.longitude,
                    "distance_miles": round(distance, 1),
                }
            )
    out.sort(key=lambda s: s["distance_miles"])
    return {"as_of": date.today().isoformat(), "stores": out}
