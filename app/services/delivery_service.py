import json
import math
from decimal import Decimal, ROUND_HALF_UP
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from flask import current_app


METERS_PER_MILE = Decimal("1609.344")
RATE_PER_MILE_KSH = Decimal("100")


class DeliveryRouteError(Exception):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


def valid_coordinates(latitude, longitude):
    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError):
        return False
    return math.isfinite(latitude) and math.isfinite(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180


def calculate_delivery_quote(pickup_latitude, pickup_longitude, destination_latitude, destination_longitude):
    api_key = current_app.config.get("GOOGLE_MAPS_SERVER_API_KEY", "")
    if not api_key:
        raise DeliveryRouteError("Route pricing is temporarily unavailable.", 503)

    params = urlencode({
        "origin": f"{pickup_latitude},{pickup_longitude}",
        "destination": f"{destination_latitude},{destination_longitude}",
        "mode": "driving",
        "key": api_key,
    })
    url = f"https://maps.googleapis.com/maps/api/directions/json?{params}"
    try:
        with urlopen(url, timeout=10) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
        raise DeliveryRouteError("Google Maps could not calculate this route. Please try again.", 503) from None

    if result.get("status") != "OK":
        if result.get("status") in ("ZERO_RESULTS", "NOT_FOUND", "INVALID_REQUEST"):
            raise DeliveryRouteError("No driving route is available between these locations.", 422)
        raise DeliveryRouteError("Route pricing is temporarily unavailable. Please try again.", 503)

    try:
        leg = result["routes"][0]["legs"][0]
        distance_meters = int(leg["distance"]["value"])
        duration_seconds = int(leg["duration"]["value"])
        polyline = result["routes"][0]["overview_polyline"]["points"]
    except (KeyError, IndexError, TypeError, ValueError):
        raise DeliveryRouteError("Google Maps returned an incomplete route.", 503) from None

    if distance_meters <= 0 or not polyline:
        raise DeliveryRouteError("No driving route is available between these locations.", 422)

    distance_miles = Decimal(distance_meters) / METERS_PER_MILE
    fee_ksh = int((distance_miles * RATE_PER_MILE_KSH).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return {
        "distance_meters": distance_meters,
        "distance_miles": str(distance_miles.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)),
        "rate_per_mile_ksh": str(RATE_PER_MILE_KSH),
        "delivery_fee_ksh": fee_ksh,
        "duration_seconds": duration_seconds,
        "route_polyline": polyline,
    }
