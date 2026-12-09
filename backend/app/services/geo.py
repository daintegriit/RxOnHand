"""Distance math for the store finder.

Haversine on stored coordinates. No geocoding call at read time: a customer
searching for a drug should not wait on a third-party API, and store locations
change roughly never. Geocode once when a store is created.
"""

from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_MILES = 3958.7613


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(sqrt(a))


def bounding_box(lat: float, lon: float, radius_miles: float) -> tuple[float, float, float, float]:
    """Cheap pre-filter so the database does the first cut before we do trig.

    Degenerates near the poles; fine for a retail pharmacy chain, wrong for a
    research vessel. Swap for PostGIS if this ever needs to be exact.
    """
    lat_delta = radius_miles / 69.0
    lon_delta = radius_miles / max(cos(radians(lat)) * 69.0, 0.1)
    return (lat - lat_delta, lat + lat_delta, lon - lon_delta, lon + lon_delta)
