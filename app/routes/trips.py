from flask import Blueprint, request, jsonify, g
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.driver import Driver
from app.models.trip import Trip
from app.utils.responses import success_response, error_response, paginate
from app.security.decorators import require_driver
from datetime import datetime, timezone
from sqlalchemy import and_, or_

trips_bp = Blueprint("trips", __name__)


def _current_driver():
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    return user, user.driver if user else None


@trips_bp.get("/trips")
@jwt_required()
def list_trips():
    user, driver = _current_driver()
    if not driver or user.role != "driver":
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
    if not driver or user.role != "driver":
        return error_response("not_found", "Driver profile not found", 404)
    trip = db.session.get(Trip, trip_id)
    if not trip or trip.driver_id != driver.id:
        return error_response("not_found", "Trip not found", 404)
    return success_response({"trip": trip.to_dict()})


@trips_bp.get("/trips/available")
@jwt_required()
def available_trips():
    user, driver = _current_driver()
    if not driver or user.role != "driver":
        return error_response("not_found", "Driver profile not found", 404)
    if driver.verification_status != "approved":
        return error_response("forbidden", "Approved drivers can accept delivery requests.", 403)
    if driver.availability_status != "online":
        return error_response("conflict", "Go online to view available delivery requests.", 409)
    query = Trip.query.filter(
        Trip.driver_id.is_(None),
        Trip.order_type == "parcel",
        or_(
            Trip.trip_status == "awaiting_driver",
            and_(Trip.trip_status == "requested", Trip.negotiation_status == "confirmed"),
        ),
    ).order_by(Trip.created_at.asc())
    return success_response(paginate(query, request.args.get("page", 1), request.args.get("per_page", 20)))


@trips_bp.post("/trips/<int:trip_id>/accept")
@jwt_required()
def accept_trip(trip_id):
    user, driver = _current_driver()
    if not driver or user.role != "driver":
        return error_response("not_found", "Driver profile not found", 404)
    if driver.verification_status != "approved":
        return error_response("forbidden", "Only approved drivers can accept deliveries.", 403)

    locked_driver = Driver.query.filter_by(id=driver.id).with_for_update().first()
    if not locked_driver or locked_driver.availability_status != "online":
        return error_response("conflict", "Go online before accepting a delivery.", 409)
    order = Trip.query.filter(
        Trip.id == trip_id,
        Trip.order_type == "parcel",
        Trip.driver_id.is_(None),
        or_(
            Trip.trip_status == "awaiting_driver",
            and_(Trip.trip_status == "requested", Trip.negotiation_status == "confirmed"),
        ),
    ).with_for_update().first()
    if not order:
        return error_response("conflict", "This delivery is no longer available.", 409)
    order.driver_id = locked_driver.id
    order.trip_status = "driver_assigned" if order.trip_status == "awaiting_driver" else "accepted"
    locked_driver.availability_status = "busy"
    db.session.commit()
    return success_response({"trip": order.to_dict()}, "Delivery accepted")


@trips_bp.patch("/trips/<int:trip_id>/status")
@jwt_required()
def update_trip_status(trip_id):
    user, driver = _current_driver()
    if not driver or user.role != "driver":
        return error_response("not_found", "Driver profile not found", 404)
    order = db.session.get(Trip, trip_id)
    if not order or order.driver_id != driver.id:
        return error_response("not_found", "Trip not found", 404)

    next_status = (request.get_json(silent=True) or {}).get("trip_status")
    allowed = {
        "driver_assigned": {"pickup_in_progress", "cancelled"},
        "pickup_in_progress": {"picked_up", "cancelled"},
        "accepted": {"arrived", "cancelled"},
        "arrived": {"picked_up", "cancelled"},
        "picked_up": {"in_transit", "in_progress", "cancelled"},
        "in_transit": {"delivered", "cancelled"},
        "in_progress": {"completed", "cancelled"},
    }
    if order.trip_status == "picked_up" and order.negotiation_status == "agreed":
        allowed["picked_up"] = {"in_transit", "cancelled"}
    elif order.trip_status == "picked_up":
        allowed["picked_up"] = {"in_progress", "cancelled"}
    if next_status not in allowed.get(order.trip_status, set()):
        return error_response("validation_error", "Invalid trip status transition.", 400)
    order.trip_status = next_status
    now = datetime.now(timezone.utc)
    if next_status in ("in_progress", "in_transit") and not order.started_at:
        order.started_at = now
    if next_status in ("completed", "delivered", "cancelled"):
        order.completed_at = now
        driver.availability_status = "online"
    db.session.commit()
    return success_response({"trip": order.to_dict()}, "Trip status updated")


@trips_bp.get("/trips/history")
@jwt_required()
def history():
    return list_trips()
