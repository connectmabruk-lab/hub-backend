from flask import Blueprint, request, jsonify, g
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.driver import Driver
from app.models.trip import Trip
from app.utils.responses import success_response, error_response, paginate
from app.security.decorators import require_driver, require_approved_driver
from app.models.negotiation import Negotiation, NegotiationOffer
from app.models.notification import Notification
from datetime import datetime, timezone

trips_bp = Blueprint("trips", __name__)


def _current_driver():
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    return user, user.driver if user else None


@trips_bp.get("/trips")
@jwt_required()
@require_driver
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
@require_driver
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


@trips_bp.get("/driver/opportunities")
@jwt_required()
@require_approved_driver
def driver_opportunities():
    query = Trip.query.filter(
        Trip.trip_status == "requested",
        Trip.driver_id.is_(None),
    ).order_by(Trip.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    paginated = paginate(query, page, per_page)
    safe_items = []
    for trip in paginated["items"]:
        safe_items.append({
            "id": trip.id,
            "pickup_area": trip.pickup_location,
            "destination_area": trip.destination,
            "trip_status": trip.trip_status,
            "proposed_price_cents": trip.fare_amount_cents,
            "created_at": trip.created_at.isoformat() if trip.created_at else None,
        })
    paginated["items"] = safe_items
    return success_response(paginated)


@trips_bp.post("/trips")
@jwt_required()
def create_trip():
    user = db.session.get(User, int(get_jwt_identity()))
    if not user or user.role != "customer":
        return error_response("forbidden", "Customer access required", 403)
    data = request.get_json(silent=True) or {}
    pickup = (data.get("pickup_location") or "").strip()
    destination = (data.get("destination") or "").strip()
    if not pickup or not destination:
        return error_response("validation_error", "Pickup and destination are required", 400)
    fare = max(0, int(data.get("fare_amount_cents") or 0))
    trip = Trip(
        sender_id=user.id,
        pickup_location=pickup,
        destination=destination,
        pickup_latitude=data.get("pickup_latitude"),
        pickup_longitude=data.get("pickup_longitude"),
        destination_latitude=data.get("destination_latitude"),
        destination_longitude=data.get("destination_longitude"),
        fare_amount_cents=fare,
        trip_status="requested",
    )
    db.session.add(trip)
    db.session.commit()
    return success_response({"trip": trip.to_dict()}, "Delivery request created", 201)


@trips_bp.get("/customer/trips")
@jwt_required()
def customer_trips():
    user = db.session.get(User, int(get_jwt_identity()))
    if not user or user.role != "customer":
        return error_response("forbidden", "Customer access required", 403)
    query = Trip.query.filter_by(sender_id=user.id).order_by(Trip.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))


@trips_bp.post("/driver/trips/<int:trip_id>/negotiate")
@jwt_required()
@require_approved_driver
def start_negotiation(trip_id):
    user = g.current_user
    trip = db.session.get(Trip, trip_id)
    if not trip or trip.trip_status != "requested" or trip.driver_id is not None:
        return error_response("not_available", "This delivery is no longer available", 409)
    amount = int((request.get_json(silent=True) or {}).get("amount_cents") or 0)
    message = (request.get_json(silent=True) or {}).get("message")
    if amount <= 0:
        return error_response("validation_error", "A valid offer amount is required", 400)
    negotiation = Negotiation.query.filter_by(trip_id=trip.id, driver_id=user.driver.id).first()
    if not negotiation:
        negotiation = Negotiation(
            trip_id=trip.id,
            driver_id=user.driver.id,
            sender_id=trip.sender_id,
            status="open",
        )
        db.session.add(negotiation)
        db.session.flush()
    offer = NegotiationOffer(
        negotiation_id=negotiation.id,
        offered_by="driver",
        amount_cents=amount,
        message=message,
        status="pending",
    )
    negotiation.current_offer_cents = amount
    db.session.add(offer)
    if trip.sender_id:
        db.session.add(Notification(
            user_id=trip.sender_id,
            title="New delivery offer",
            message="A driver submitted an offer for your parcel.",
            notification_type="new_offer",
        ))
    db.session.commit()
    return success_response({"negotiation_id": negotiation.id, "offer_id": offer.id}, "Offer submitted", 201)


@trips_bp.get("/driver/negotiations")
@jwt_required()
@require_approved_driver
def driver_negotiations():
    user = g.current_user
    negotiations = Negotiation.query.filter_by(driver_id=user.driver.id).order_by(Negotiation.updated_at.desc()).all()
    result = []
    for negotiation in negotiations:
        result.append({
            "id": negotiation.id,
            "trip_id": negotiation.trip_id,
            "status": negotiation.status,
            "current_offer_cents": negotiation.current_offer_cents,
            "offers": [{"id": o.id, "offered_by": o.offered_by, "amount_cents": o.amount_cents, "message": o.message, "status": o.status, "created_at": o.created_at.isoformat()} for o in negotiation.offers],
        })
    return success_response(result)


@trips_bp.get("/customer/trips/<int:trip_id>/negotiations")
@jwt_required()
def customer_trip_negotiations(trip_id):
    user = db.session.get(User, int(get_jwt_identity()))
    trip = db.session.get(Trip, trip_id)
    if not user or user.role != "customer":
        return error_response("forbidden", "Customer access required", 403)
    if not trip or trip.sender_id != user.id:
        return error_response("not_found", "Delivery request not found", 404)
    negotiations = Negotiation.query.filter_by(trip_id=trip.id).all()
    result = []
    for negotiation in negotiations:
        result.append({
            "id": negotiation.id,
            "status": negotiation.status,
            "current_offer_cents": negotiation.current_offer_cents,
            "offers": [{"id": o.id, "offered_by": o.offered_by, "amount_cents": o.amount_cents, "message": o.message, "status": o.status, "created_at": o.created_at.isoformat()} for o in negotiation.offers],
        })
    return success_response(result)


@trips_bp.post("/customer/negotiations/<int:negotiation_id>/respond")
@jwt_required()
def respond_customer_negotiation(negotiation_id):
    user = db.session.get(User, int(get_jwt_identity()))
    if not user or user.role != "customer":
        return error_response("forbidden", "Customer access required", 403)
    negotiation = db.session.get(Negotiation, negotiation_id)
    if not negotiation or negotiation.sender_id != user.id:
        return error_response("not_found", "Negotiation not found", 404)
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    if action not in ("accept", "counter", "reject"):
        return error_response("validation_error", "Invalid negotiation action", 400)
    trip = db.session.query(Trip).filter(Trip.id == negotiation.trip_id).with_for_update().first()
    if not trip or trip.trip_status != "requested" or trip.driver_id is not None:
        return error_response("not_available", "This delivery is no longer available", 409)
    if action == "counter":
        amount = int(data.get("amount_cents") or 0)
        if amount <= 0:
            return error_response("validation_error", "A valid counteroffer amount is required", 400)
        offer = NegotiationOffer(
            negotiation_id=negotiation.id,
            offered_by="sender",
            amount_cents=amount,
            message=data.get("message"),
            status="pending",
        )
        negotiation.current_offer_cents = amount
        db.session.add(offer)
    elif action == "reject":
        negotiation.status = "rejected"
    else:
        negotiation.status = "accepted"
        trip.driver_id = negotiation.driver_id
        trip.trip_status = "accepted"
        trip.fare_amount_cents = negotiation.current_offer_cents or trip.fare_amount_cents
        for competing in Negotiation.query.filter(
            Negotiation.trip_id == trip.id,
            Negotiation.id != negotiation.id,
        ).all():
            competing.status = "cancelled"
        if negotiation.driver and negotiation.driver.user:
            db.session.add(Notification(
                user_id=negotiation.driver.user.id,
                title="Offer accepted",
                message="Your delivery offer was accepted.",
                notification_type="offer_accepted",
            ))
    db.session.commit()
    return success_response({"negotiation": {
        "id": negotiation.id,
        "status": negotiation.status,
        "current_offer_cents": negotiation.current_offer_cents,
        "trip_status": trip.trip_status,
    }}, "Negotiation updated")
