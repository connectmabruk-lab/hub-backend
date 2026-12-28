from flask import Blueprint, request, jsonify, g
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.driver import Driver
from app.models.trip import Trip
from app.utils.responses import success_response, error_response, paginate
from app.security.decorators import require_driver
from datetime import datetime, timezone

trips_bp = Blueprint("trips", __name__)


def _current_driver():
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    return user, user.driver if user else None


@trips_bp.get("/trips")
@jwt_required()
def list_trips():
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    status = request.args.get("status")
    query = Trip.query.filter_by(driver_id=driver.id)
    if status:
        query = query.filter_by(trip_status=status)
    query = query.order_by(Trip.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))


@trips_bp.get("/trips/<int:trip_id>")
@jwt_required()
def get_trip(trip_id):
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    trip = db.session.get(Trip, trip_id)
    if not trip or trip.driver_id != driver.id:
        return error_response("not_found", "Trip not found", 404)
    return success_response({"trip": trip.to_dict()})


@trips_bp.get("/trips/history")
@jwt_required()
def history():
    return list_trips()
