import json
import logging
import math
import re
from decimal import Decimal, ROUND_HALF_UP
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from flask import current_app


METERS_PER_MILE = Decimal("1609.344")
RATE_PER_MILE_KSH = Decimal("100")
GOOGLE_PLACES_URL = "https://places.googleapis.com/v1/places"
GOOGLE_PLACES_AUTOCOMPLETE_URL = "https://places.googleapis.com/v1/places:autocomplete"
GOOGLE_PLACES_FIELD_MASK = "id,displayName,formattedAddress,location"
GOOGLE_PLACES_AUTOCOMPLETE_FIELD_MASK = "suggestions.placePrediction.placeId,suggestions.placePrediction.text.text"
GOOGLE_ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
GOOGLE_ROUTES_FIELD_MASK = "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline"
GOOGLE_GEOCODING_URL = "https://maps.googleapis.com/maps/api/geocode/json"
GOOGLE_STATIC_MAPS_URL = "https://maps.googleapis.com/maps/api/staticmap"
logger = logging.getLogger(__name__)


class DeliveryRouteError(Exception):
    def __init__(self, code, message, status=503):
        super().__init__(message)
        self.code = code
        self.status = status


def valid_coordinates(latitude, longitude):
    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError):
        return False
    return math.isfinite(latitude) and math.isfinite(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180


def _server_api_key():
    return current_app.config.get("GOOGLE_MAPS_API_KEY") or ""


def _provider_failure(error, service):
    details = {}
    try:
        details = json.loads(error.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
        pass

    provider_error = details.get("error", {}) if isinstance(details, dict) else {}
    provider_status = provider_error.get("status", "") if isinstance(provider_error, dict) else ""
    provider_message = provider_error.get("message", "") if isinstance(provider_error, dict) else ""
    reasons = []
    if isinstance(provider_error, dict):
        for detail in provider_error.get("details", []):
            if isinstance(detail, dict):
                metadata = detail.get("metadata")
                if isinstance(metadata, dict):
                    reasons.extend(str(value) for value in metadata.values())
                if detail.get("reason"):
                    reasons.append(str(detail["reason"]))
    diagnostic = " ".join((provider_status, provider_message, *reasons)).lower()

    if error.code == 429 or "resource_exhausted" in diagnostic or "quota" in diagnostic:
        code, message, status = "google_quota_exceeded", "Google Maps is temporarily over quota. Please try again later.", 503
    elif "billing" in diagnostic:
        code, message, status = "google_billing_disabled", "Google Maps billing is unavailable. Please try again later.", 503
    elif any(term in diagnostic for term in ("service_disabled", "api not enabled", "has not been used", "api_key_service_blocked")):
        code, message, status = "google_api_not_enabled", "A required Google Maps API is not enabled for this service.", 503
    elif any(term in diagnostic for term in ("api_key_invalid", "invalid api key", "invalid key", "credential")):
        code, message, status = "google_invalid_credentials", "Google Maps could not authorize this request.", 503
    elif error.code in (401, 403) or "permission_denied" in diagnostic:
        code, message, status = "google_access_denied", "Google Maps access is restricted for this request.", 503
    elif error.code in (400, 404):
        code = "invalid_location" if service == "places" else "route_not_found"
        message = "Select a valid location." if service == "places" else "No driving route is available between these locations."
        status = 422
    else:
        code, message, status = "google_service_unavailable", "Google Maps is temporarily unavailable. Please try again.", 503

    logger.warning("Google %s request failed: %s (HTTP %s)", service, code, error.code)
    return DeliveryRouteError(code, message, status)


def _network_failure(service, error):
    if isinstance(error, TimeoutError) or (
        isinstance(error, URLError) and isinstance(error.reason, TimeoutError)
    ):
        code = "google_timeout"
        message = "Google Maps took too long to respond. Please try again."
    else:
        code = "google_network_error"
        message = "Google Maps could not be reached. Check your connection and try again."
    logger.warning("Google %s request failed: %s", service, code)
    return DeliveryRouteError(code, message, 503)


def _decode_google_response(response, service):
    try:
        return json.loads(response.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        logger.warning("Google %s returned an invalid response.", service)
        raise DeliveryRouteError(
            "google_invalid_response",
            "Google Maps returned an invalid response. Please try again.",
            503,
        ) from None


def autocomplete_google_places(query):
    api_key = _server_api_key()
    if not api_key:
        logger.error("Google Maps server key is not configured.")
        raise DeliveryRouteError(
            "google_maps_not_configured",
            "Google Maps location services are not configured.",
            503,
        )

    request = Request(
        GOOGLE_PLACES_AUTOCOMPLETE_URL,
        data=json.dumps({
            "input": query,
            "locationBias": {
                "circle": {
                    "center": {"latitude": -1.2864, "longitude": 36.8172},
                    "radius": 50000,
                }
            },
            "languageCode": "en",
            "regionCode": "KE",
        }).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": GOOGLE_PLACES_AUTOCOMPLETE_FIELD_MASK,
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=10) as response:
            result = _decode_google_response(response, "Places")
    except HTTPError as error:
        raise _provider_failure(error, "places") from None
    except (URLError, TimeoutError) as error:
        raise _network_failure("Places", error) from None

    if not isinstance(result, dict):
        raise DeliveryRouteError(
            "google_invalid_response",
            "Google Places returned an invalid suggestion response.",
            503,
        )

    suggestions = []
    for item in result.get("suggestions", []):
        prediction = item.get("placePrediction") if isinstance(item, dict) else None
        if not isinstance(prediction, dict):
            continue
        place_id = prediction.get("placeId")
        text = prediction.get("text", {}).get("text") if isinstance(prediction.get("text"), dict) else None
        if isinstance(place_id, str) and place_id and isinstance(text, str) and text:
            suggestions.append({"place_id": place_id, "text": text[:512]})
        if len(suggestions) == 5:
            break
    return suggestions


def resolve_google_place(place_id):
    api_key = _server_api_key()
    if not api_key:
        logger.error("Google Maps server key is not configured.")
        raise DeliveryRouteError(
            "google_maps_not_configured",
            "Google Maps location services are not configured.",
            503,
        )

    request = Request(
        f"{GOOGLE_PLACES_URL}/{quote(place_id, safe='')}",
        headers={
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": GOOGLE_PLACES_FIELD_MASK,
        },
        method="GET",
    )
    try:
        with urlopen(request, timeout=10) as response:
            place = _decode_google_response(response, "Places")
    except HTTPError as error:
        raise _provider_failure(error, "places") from None
    except (URLError, TimeoutError) as error:
        raise _network_failure("Places", error) from None

    try:
        place_id_value = place["id"]
        address = place["formattedAddress"].strip()
        display_name = place.get("displayName", {}).get("text", "").strip() or address
        latitude = float(place["location"]["latitude"])
        longitude = float(place["location"]["longitude"])
    except (AttributeError, KeyError, TypeError, ValueError):
        logger.warning("Google Places returned incomplete place details.")
        raise DeliveryRouteError(
            "google_invalid_response",
            "Google Places couldn’t confirm this location. Choose another suggestion.",
            503,
        ) from None

    if not isinstance(place_id_value, str) or not address or len(address) > 255 or not valid_coordinates(latitude, longitude):
        raise DeliveryRouteError(
            "invalid_location",
            "Google Places couldn’t confirm this location. Choose another suggestion.",
            422,
        )
    return {
        "place_id": place_id_value,
        "display_name": display_name[:255],
        "address": address,
        "latitude": latitude,
        "longitude": longitude,
    }


def reverse_geocode_google_location(latitude, longitude):
    api_key = _server_api_key()
    if not api_key:
        logger.error("Google Maps server key is not configured.")
        raise DeliveryRouteError(
            "google_maps_not_configured",
            "Google Maps location services are not configured.",
            503,
        )
    if not valid_coordinates(latitude, longitude):
        raise DeliveryRouteError("invalid_location", "Select a valid current location.", 422)

    query = urlencode({
        "latlng": f"{float(latitude)},{float(longitude)}",
        "key": api_key,
        "language": "en",
        "region": "ke",
    })
    request = Request(f"{GOOGLE_GEOCODING_URL}?{query}", method="GET")
    try:
        with urlopen(request, timeout=10) as response:
            result = _decode_google_response(response, "Geocoding")
    except HTTPError as error:
        raise _provider_failure(error, "places") from None
    except (URLError, TimeoutError) as error:
        raise _network_failure("Geocoding", error) from None

    if result.get("status") != "OK" or not result.get("results"):
        status = result.get("status")
        if status in ("ZERO_RESULTS",):
            raise DeliveryRouteError("invalid_location", "Google Maps couldn’t identify this location.", 422)
        if status == "OVER_QUERY_LIMIT":
            raise DeliveryRouteError(
                "google_quota_exceeded",
                "Google Maps is temporarily over quota. Please try again later.",
                503,
            )
        if status == "REQUEST_DENIED":
            raise DeliveryRouteError(
                "google_access_denied",
                "Google Maps access is restricted for this request.",
                503,
            )
        logger.warning("Google Geocoding request failed: google_service_unavailable")
        raise DeliveryRouteError(
            "google_service_unavailable",
            "Google Maps is temporarily unavailable. Please try again.",
            503,
        )

    first = result["results"][0]
    place_id = first.get("place_id")
    address = first.get("formatted_address")
    if not isinstance(place_id, str) or not isinstance(address, str) or not address:
        raise DeliveryRouteError("invalid_location", "Google Maps couldn’t identify this location.", 422)
    return {
        "place_id": place_id,
        "display_name": address[:255],
        "address": address[:255],
        "latitude": float(latitude),
        "longitude": float(longitude),
    }


def fetch_static_route_map(pickup, destination, route_polyline, fixed_center=None):
    api_key = _server_api_key()
    if not api_key:
        logger.error("Google Maps server key is not configured.")
        raise DeliveryRouteError(
            "google_maps_not_configured",
            "Google Maps route previews are not configured.",
            503,
        )
    if not pickup and not destination and not fixed_center:
        raise DeliveryRouteError("invalid_location", "Select a location to preview the map.", 422)
    if route_polyline and (len(route_polyline) > 10000 or "|" in route_polyline or not route_polyline.isascii()):
        raise DeliveryRouteError("invalid_location", "The route preview is invalid.", 400)

    parameters = [
        ("size", "640x400"),
        ("scale", "2"),
        ("maptype", "roadmap"),
        ("language", "en"),
        ("region", "ke"),
    ]
    if fixed_center:
        parameters.extend([
            ("center", f"{fixed_center[0]},{fixed_center[1]}"),
            ("zoom", "12"),
        ])
    if pickup:
        parameters.append(("markers", f"color:green|label:P|{pickup[0]},{pickup[1]}"))
    if destination:
        parameters.append(("markers", f"color:red|label:D|{destination[0]},{destination[1]}"))
    if route_polyline:
        parameters.append(("path", f"weight:5|color:0xE59412FF|enc:{route_polyline}"))
    parameters.append(("key", api_key))
    request = Request(f"{GOOGLE_STATIC_MAPS_URL}?{urlencode(parameters)}", method="GET")
    try:
        with urlopen(request, timeout=10) as response:
            content_type = response.headers.get_content_type()
            image = response.read()
    except HTTPError as error:
        raise _provider_failure(error, "routes") from None
    except (URLError, TimeoutError) as error:
        raise _network_failure("Static Maps", error) from None

    if not content_type.startswith("image/") or not image:
        logger.warning("Google Static Maps returned an invalid response.")
        raise DeliveryRouteError(
            "google_invalid_response",
            "Google Maps returned an invalid map preview. Please try again.",
            503,
        )
    return image, content_type


def calculate_delivery_quote(pickup_latitude, pickup_longitude, destination_latitude, destination_longitude):
    api_key = _server_api_key()
    if not api_key:
        logger.error("Google Maps server key is not configured.")
        raise DeliveryRouteError(
            "google_maps_not_configured",
            "Google Maps route pricing is not configured.",
            503,
        )
    if not valid_coordinates(pickup_latitude, pickup_longitude) or not valid_coordinates(
        destination_latitude, destination_longitude
    ):
        raise DeliveryRouteError("invalid_location", "Select valid pickup and delivery locations.", 422)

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
            result = _decode_google_response(response, "Routes")
    except HTTPError as error:
        raise _provider_failure(error, "routes") from None
    except (URLError, TimeoutError) as error:
        raise _network_failure("Routes", error) from None

    try:
        route = result["routes"][0]
        distance_meters = int(route["distanceMeters"])
        duration_value = route["duration"]
        duration_match = re.fullmatch(r"(\d+(?:\.\d+)?)s", duration_value)
        duration_seconds = int(float(duration_match.group(1))) if duration_match else 0
        polyline = route["polyline"]["encodedPolyline"]
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise DeliveryRouteError(
            "route_not_found",
            "No driving route is available between these locations.",
            422,
        ) from None

    if distance_meters <= 0 or not polyline:
        raise DeliveryRouteError(
            "route_not_found",
            "No driving route is available between these locations.",
            422,
        )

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
