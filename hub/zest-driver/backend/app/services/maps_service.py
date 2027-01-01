import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

from flask import current_app


class GoogleMapsError(RuntimeError):
    pass


def google_maps_configured():
    return bool(current_app.config.get("GOOGLE_MAPS_API_KEY"))


def cloudinary_configured():
    return all((
        current_app.config.get("CLOUDINARY_CLOUD_NAME"),
        current_app.config.get("CLOUDINARY_API_KEY"),
        current_app.config.get("CLOUDINARY_API_SECRET"),
    ))


def places_autocomplete(search_text):
    _require_api_key()
    response = _google_request(
        "https://places.googleapis.com/v1/places:autocomplete",
        method="POST",
        payload={"input": search_text, "languageCode": "en", "regionCode": "KE"},
        field_mask="places.id,places.displayName,places.formattedAddress",
    )
    return [
        {
            "place_id": place.get("id"),
            "text": place.get("formattedAddress") or (place.get("displayName") or {}).get("text", ""),
        }
        for place in response.get("places", [])
        if place.get("id")
    ]


def place_details(place_id):
    _require_api_key()
    response = _google_request(
        f"https://places.googleapis.com/v1/places/{quote(place_id, safe='')}",
        field_mask="id,displayName,formattedAddress,location",
    )
    location = response.get("location") or {}
    display_name = (response.get("displayName") or {}).get("text") or response.get("formattedAddress")
    return {
        "place_id": response.get("id", place_id),
        "display_name": display_name or "",
        "address": response.get("formattedAddress") or display_name or "",
        "latitude": location.get("latitude"),
        "longitude": location.get("longitude"),
    }


def reverse_geocode(latitude, longitude):
    api_key = _require_api_key()
    query = urlencode({"latlng": f"{latitude},{longitude}", "key": api_key})
    response = _google_request(f"https://maps.googleapis.com/maps/api/geocode/json?{query}")
    if response.get("status") != "OK" or not response.get("results"):
        raise GoogleMapsError("Google Maps could not identify this location")
    result = response["results"][0]
    return {
        "place_id": result.get("place_id"),
        "display_name": result.get("formatted_address"),
        "address": result.get("formatted_address"),
        "latitude": result["geometry"]["location"]["lat"],
        "longitude": result["geometry"]["location"]["lng"],
    }


def calculate_driving_route(pickup_place_id, destination_place_id):
    _require_api_key()
    response = _google_request(
        "https://routes.googleapis.com/directions/v2:computeRoutes",
        method="POST",
        payload={
            "origin": {"placeId": pickup_place_id},
            "destination": {"placeId": destination_place_id},
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_UNAWARE",
            "polylineQuality": "OVERVIEW",
        },
        field_mask="routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline",
    )
    routes = response.get("routes") or []
    if not routes:
        raise GoogleMapsError("Google Maps could not calculate a driving route for these locations")
    route = routes[0]
    distance_meters = route.get("distanceMeters")
    duration_seconds = _duration_seconds(route.get("duration"))
    encoded_polyline = (route.get("polyline") or {}).get("encodedPolyline")
    if not isinstance(distance_meters, int) or distance_meters <= 0 or duration_seconds <= 0 or not encoded_polyline:
        raise GoogleMapsError("Google Maps returned an incomplete driving route")
    return {
        "distance_meters": distance_meters,
        "duration_seconds": duration_seconds,
        "route_polyline": encoded_polyline,
    }


def _google_request(url, method="GET", payload=None, field_mask=None):
    headers = {}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if field_mask:
        headers["X-Goog-FieldMask"] = field_mask
    if url.startswith("https://places.googleapis.com") or url.startswith("https://routes.googleapis.com"):
        headers["X-Goog-Api-Key"] = _require_api_key()
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=8) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise GoogleMapsError(f"Google Maps request failed with HTTP {error.code}") from error
    except (URLError, TimeoutError) as error:
        raise GoogleMapsError("Google Maps is temporarily unavailable") from error
    except json.JSONDecodeError as error:
        raise GoogleMapsError("Google Maps returned an invalid response") from error
    if result.get("error"):
        raise GoogleMapsError("Google Maps could not complete the request")
    return result


def _require_api_key():
    key = current_app.config.get("GOOGLE_MAPS_API_KEY")
    if not key:
        raise GoogleMapsError("Google Maps is not configured")
    return key


def _duration_seconds(value):
    if not isinstance(value, str) or not value.endswith("s"):
        return 0
    try:
        return int(float(value[:-1]))
    except ValueError:
        return 0
