import json
import math
import re
from decimal import Decimal, ROUND_HALF_UP
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import current_app


METERS_PER_MILE = Decimal("1609.344")
RATE_PER_MILE_KSH = Decimal("100")
GOOGLE_ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
GOOGLE_ROUTES_FIELD_MASK = "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline"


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

    payload = {
        "origin": {"location": {"latLng": {
            "latitude": float(pickup_latitude),
            "longitude": float(pickup_longitude),
        }}},
        "destination": {"location": {"latLng": {
            "latitude": float(destination_latitude),
            "longitude": float(destination_longitude),
        }}},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
        "computeAlternativeRoutes": False,
        "languageCode": "en-KE",
        "units": "METRIC",
    }
    request = Request(
        GOOGLE_ROUTES_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": GOOGLE_ROUTES_FIELD_MASK,
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=10) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        if error.code in (400, 404):
            raise DeliveryRouteError("No driving route is available between these locations.", 422) from None
        raise DeliveryRouteError("Google Maps route pricing is temporarily unavailable.", 503) from None
    except (URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
        raise DeliveryRouteError("Google Maps could not calculate this route. Please try again.", 503) from None

    try:
        route = result["routes"][0]
        distance_meters = int(route["distanceMeters"])
        duration_value = route["duration"]
        duration_match = re.fullmatch(r"(\d+(?:\.\d+)?)s", duration_value)
        duration_seconds = int(float(duration_match.group(1))) if duration_match else 0
        polyline = route["polyline"]["encodedPolyline"]
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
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
