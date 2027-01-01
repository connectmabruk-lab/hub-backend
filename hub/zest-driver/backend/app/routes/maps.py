import hashlib
import math
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models.trip import DeliveryQuote
from app.services.delivery_pricing import PricingConfigurationError, calculate_delivery_price
from app.services.maps_service import (
    GoogleMapsError,
    calculate_driving_route,
    place_details,
    places_autocomplete,
    reverse_geocode,
)
from app.utils.responses import error_response, success_response

maps_bp = Blueprint("maps", __name__)


@maps_bp.get("/maps/config")
def maps_config():
    return jsonify({
        "google_maps_enabled": bool(current_app.config.get("GOOGLE_MAPS_API_KEY")),
        "offline_svg_available": True,
    })


@maps_bp.post("/maps/places/autocomplete")
@jwt_required()
def maps_places_autocomplete():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "Search text is required", 400)
    search_text = data.get("input")
    if not isinstance(search_text, str) or len(search_text.strip()) < 3:
        return error_response("validation_error", "Enter at least three characters to search", 400)
    try:
        suggestions = places_autocomplete(search_text.strip()[:200])
    except GoogleMapsError as error:
        return error_response("route_unavailable", str(error), 503)
    return success_response({"suggestions": suggestions})


@maps_bp.get("/maps/places/details/<string:place_id>")
@jwt_required()
def maps_place_details(place_id):
    if not place_id or len(place_id) > 255:
        return error_response("validation_error", "A valid place ID is required", 400)
    try:
        result = place_details(place_id)
    except GoogleMapsError as error:
        return error_response("route_unavailable", str(error), 503)
    if result["latitude"] is None or result["longitude"] is None:
        return error_response("route_unavailable", "Google Maps returned no coordinates for this place", 503)
    return success_response(result)


@maps_bp.post("/maps/places/reverse")
@jwt_required()
def maps_reverse_geocode():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "Valid latitude and longitude are required", 400)
    try:
        latitude = float(data.get("latitude"))
        longitude = float(data.get("longitude"))
    except (TypeError, ValueError):
        return error_response("validation_error", "Valid latitude and longitude are required", 400)
    if not math.isfinite(latitude) or not math.isfinite(longitude) or not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        return error_response("validation_error", "Valid latitude and longitude are required", 400)
    try:
        result = reverse_geocode(latitude, longitude)
    except GoogleMapsError as error:
        return error_response("route_unavailable", str(error), 503)
    return success_response(result)


@maps_bp.post("/customer/route-quotes")
@jwt_required()
def customer_route_quote():
    user_id = int(get_jwt_identity())
    from app.models.user import User

    user = db.session.get(User, user_id)
    if not user or user.role != "customer":
        return error_response("forbidden", "Customer access required", 403)

    data = request.get_json(silent=True) or {}
    pickup_place_id = data.get("pickup_place_id")
    destination_place_id = data.get("destination_place_id")
    if (
        not isinstance(pickup_place_id, str)
        or not isinstance(destination_place_id, str)
        or not pickup_place_id
        or not destination_place_id
        or len(pickup_place_id) > 255
        or len(destination_place_id) > 255
        or pickup_place_id == destination_place_id
    ):
        return error_response("validation_error", "Choose distinct pickup and destination places", 400)

    try:
        pickup = place_details(pickup_place_id)
        destination = place_details(destination_place_id)
        route = calculate_driving_route(pickup_place_id, destination_place_id)
        pricing = calculate_delivery_price(route["distance_meters"])
    except GoogleMapsError as error:
        return error_response("route_unavailable", str(error), 503)
    except (ValueError, PricingConfigurationError) as error:
        return error_response("pricing_unavailable", str(error), 503)
    if (
        pickup["latitude"] is None
        or pickup["longitude"] is None
        or destination["latitude"] is None
        or destination["longitude"] is None
    ):
        return error_response("route_unavailable", "Google Maps returned incomplete location details", 503)

    quote_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    quote = DeliveryQuote(
        sender_id=user.id,
        token_hash=hashlib.sha256(quote_token.encode("utf-8")).hexdigest(),
        pickup_place_id=pickup_place_id,
        destination_place_id=destination_place_id,
        distance_meters=route["distance_meters"],
        distance_miles=Decimal(route["distance_meters"]) / Decimal("1609.344"),
        billable_miles=pricing["billable_miles"],
        rate_per_mile_ksh=pricing["rate_per_mile_ksh"],
        delivery_fee_ksh=pricing["delivery_fee_ksh"],
        minimum_delivery_fee_ksh=pricing["minimum_delivery_fee_ksh"],
        maximum_delivery_fee_ksh=pricing["maximum_delivery_fee_ksh"],
        duration_seconds=route["duration_seconds"],
        route_polyline=route["route_polyline"],
        pickup=pickup,
        destination=destination,
        created_at=now,
        expires_at=now + timedelta(minutes=15),
    )
    db.session.add(quote)
    db.session.commit()

    return success_response({
        "pickup": pickup,
        "destination": destination,
        "distance_meters": quote.distance_meters,
        "distance_miles": f"{quote.distance_miles:.2f}",
        "billable_miles": quote.billable_miles,
        "rate_per_mile_ksh": str(quote.rate_per_mile_ksh),
        "delivery_fee_ksh": quote.delivery_fee_ksh,
        "minimum_delivery_fee_ksh": quote.minimum_delivery_fee_ksh,
        "maximum_delivery_fee_ksh": quote.maximum_delivery_fee_ksh,
        "duration_seconds": quote.duration_seconds,
        "route_polyline": quote.route_polyline,
        "quote_token": quote_token,
    })
