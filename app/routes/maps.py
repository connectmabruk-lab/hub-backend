from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import jwt_required

from app.extensions import limiter
from app.services.delivery_service import (
    DeliveryRouteError,
    autocomplete_google_places,
    resolve_google_place,
    reverse_geocode_google_location,
    valid_coordinates,
)
from app.utils.responses import error_response, success_response

maps_bp = Blueprint("maps", __name__)


@maps_bp.get("/maps/config")
def maps_config():
    return jsonify({
        "google_maps_enabled": bool(current_app.config.get("GOOGLE_MAPS_API_KEY")),
    })


@maps_bp.post("/maps/places/autocomplete")
@jwt_required()
@limiter.limit("30 per minute")
def places_autocomplete():
    data = request.get_json(silent=True)
    query = data.get("input") if isinstance(data, dict) else None
    if not isinstance(query, str) or not 3 <= len(query.strip()) <= 120:
        return error_response("validation_error", "Enter a location with 3 to 120 characters.", 400)
    try:
        suggestions = autocomplete_google_places(query.strip())
    except DeliveryRouteError as error:
        return error_response(error.code, str(error), error.status)
    return success_response({"suggestions": suggestions})


@maps_bp.get("/maps/places/details/<string:place_id>")
@jwt_required()
@limiter.limit("30 per minute")
def place_details(place_id):
    if not place_id or len(place_id) > 512:
        return error_response("validation_error", "Choose a valid Google Places suggestion.", 400)
    try:
        place = resolve_google_place(place_id)
    except DeliveryRouteError as error:
        return error_response(error.code, str(error), error.status)
    return success_response(place)
@maps_bp.post("/maps/places/reverse")
@jwt_required()
@limiter.limit("20 per minute")
def reverse_geocode():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not valid_coordinates(data.get("latitude"), data.get("longitude")):
        return error_response("validation_error", "Provide valid latitude and longitude.", 400)
    try:
        place = reverse_geocode_google_location(data["latitude"], data["longitude"])
    except DeliveryRouteError as error:
        return error_response(error.code, str(error), error.status)
    return success_response(place)
