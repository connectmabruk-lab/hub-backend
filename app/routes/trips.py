from datetime import datetime, timedelta, timezone
import logging
import math

from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import and_, or_, update
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models.user import User
from app.models.driver import Driver
from app.models.negotiation import Negotiation, NegotiationOffer
from app.models.trip import Trip
from app.models.driver_location import DriverLocation
from app.utils.responses import success_response, error_response, paginate
from app.security.decorators import require_approved_driver
from app.services.delivery_pricing import amount_within_delivery_bounds
from app.services.delivery_service import DeliveryRouteError, calculate_driving_route, valid_coordinates
from app.services.negotiation_service import (
    clean_offer_message,
    create_offer,
    negotiation_is_expired,
    price_range_message,
    record_trip_status,
    serialize_negotiation,
)
from app.services.notification_service import create_notification
from app.services.vehicle_capacity import (
    can_carry_parcel,
    maximum_vehicle_weight_kg,
    normalize_vehicle_category,
)

trips_bp = Blueprint("trips", __name__)
logger = logging.getLogger(__name__)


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
    category = normalize_vehicle_category(driver.vehicle_category)
    legacy_queue = and_(
        or_(
            Trip.trip_status == "awaiting_driver",
            and_(Trip.trip_status == "requested", Trip.negotiation_status == "confirmed"),
        ),
        or_(
            Trip.required_vehicle_category.is_(None),
            Trip.required_vehicle_category == category,
        ),
    )
    marketplace_queue = and_(
        Trip.trip_status == "requested",
        Trip.negotiations.any(Negotiation.driver_id.is_(None)),
        Trip.parcel_weight_kg <= maximum_vehicle_weight_kg(driver.vehicle_category),
        or_(
            Trip.required_vehicle_category.is_(None),
            Trip.required_vehicle_category == category,
        ),
    )
    query = Trip.query.filter(
        Trip.driver_id.is_(None),
        Trip.order_type == "parcel",
        or_(legacy_queue, marketplace_queue),
    ).order_by(Trip.created_at.asc())
    page, per_page = _pagination_args()
    if page is None:
        return error_response("validation_error", "Page values must be whole numbers.", 400)
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    items = []
    for trip in pagination.items:
        if trip.negotiations and not can_carry_parcel(driver, trip):
            continue
        items.append(_safe_driver_trip(trip, driver.id))
    return success_response({
        "items": items,
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
    })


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
    next_status = "driver_assigned" if order.trip_status == "awaiting_driver" else "accepted"
    record_trip_status(order, next_status, user.id)
    order.driver_id = locked_driver.id
    order.vehicle_id = locked_driver.vehicle_id
    locked_driver.availability_status = "busy"
    order.confirmed_at = datetime.now(timezone.utc)
    db.session.commit()
    return success_response({"trip": order.to_dict()}, "Delivery accepted")


@trips_bp.patch("/trips/<int:trip_id>/status")
@jwt_required()
def update_trip_status(trip_id):
    user, driver = _current_driver()
    if not driver or user.role != "driver":
        return error_response("not_found", "Driver profile not found", 404)
    order = Trip.query.filter_by(id=trip_id).with_for_update().first()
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
    record_trip_status(order, next_status, user.id)
    now = datetime.now(timezone.utc)
    if next_status in ("in_progress", "in_transit") and not order.started_at:
        order.started_at = now
    if next_status in ("completed", "delivered", "cancelled"):
        order.completed_at = now
        driver.availability_status = "online"
        DriverLocation.query.filter_by(driver_id=driver.id, trip_id=order.id).delete()
    if order.customer_id:
        status_label = next_status.replace("_", " ")
        create_notification(
            order.customer_id,
            "trip.status_updated",
            "Delivery status updated",
            f"Your delivery {order.order_reference or f'#{order.id}'} is now {status_label}.",
            resource_type="parcel",
            resource_id=order.id,
            payload={"order_reference": order.order_reference, "trip_status": next_status},
        )
    db.session.commit()
    return success_response({"trip": order.to_dict()}, "Trip status updated")


@trips_bp.post("/driver/trips/<int:trip_id>/location")
@jwt_required()
@require_approved_driver
@limiter.limit("6/minute")
def update_driver_location(trip_id):
    user, driver = _current_driver()
    if not user or user.role != "driver" or not driver:
        return error_response("not_found", "Driver profile not found", 404)
    if driver.verification_status != "approved":
        return error_response("forbidden", "Only approved drivers can share delivery location.", 403)

    trip = Trip.query.filter_by(id=trip_id, driver_id=driver.id, order_type="parcel").first()
    if not trip:
        return error_response("not_found", "Active delivery not found.", 404)
    active_statuses = {
        "driver_assigned", "pickup_in_progress", "accepted", "arrived",
        "picked_up", "in_transit", "in_progress",
    }
    if trip.trip_status not in active_statuses:
        return error_response("conflict", "Location can only be shared during an active delivery.", 409)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A valid GPS location is required.", 400)
    latitude = data.get("latitude")
    longitude = data.get("longitude")
    accuracy = data.get("accuracy_meters")
    if (
        isinstance(latitude, bool) or isinstance(longitude, bool)
        or not valid_coordinates(latitude, longitude)
    ):
        return error_response("validation_error", "Provide valid GPS coordinates.", 400)
    if accuracy is not None and (
        isinstance(accuracy, bool)
        or not isinstance(accuracy, (int, float))
        or not math.isfinite(accuracy)
        or accuracy < 0
        or accuracy > 10000
    ):
        return error_response("validation_error", "GPS accuracy must be between 0 and 10000 meters.", 400)

    route_leg = trip.trip_status in {"picked_up", "in_transit", "in_progress"}
    if route_leg:
        destination = (trip.destination_latitude, trip.destination_longitude)
    else:
        destination = (trip.pickup_latitude, trip.pickup_longitude)
    route = None
    route_error = None
    if all(value is not None for value in destination):
        try:
            route = calculate_driving_route(latitude, longitude, *destination)
        except DeliveryRouteError as error:
            route_error = {"code": error.code, "message": str(error)}
            logger.warning("Live route unavailable for trip %s: %s", trip.id, error.code)
    else:
        route_error = {
            "code": "route_coordinates_unavailable",
            "message": "A route and ETA are unavailable for this delivery.",
        }

    trip = (
        Trip.query.filter_by(id=trip_id, driver_id=driver.id, order_type="parcel")
        .with_for_update()
        .populate_existing()
        .first()
    )
    if not trip or trip.trip_status not in active_statuses:
        return error_response("conflict", "Location can only be shared during an active delivery.", 409)
    current_route_leg = trip.trip_status in {"picked_up", "in_transit", "in_progress"}
    if current_route_leg != route_leg:
        route = None
        route_error = {
            "code": "trip_status_changed",
            "message": "The delivery stage changed. A fresh route will be available with the next GPS update.",
        }

    location = DriverLocation.query.filter_by(driver_id=driver.id).first()
    if location is None:
        location = DriverLocation(driver_id=driver.id, trip_id=trip.id)
        db.session.add(location)
    location.trip_id = trip.id
    location.latitude = float(latitude)
    location.longitude = float(longitude)
    location.accuracy_meters = float(accuracy) if accuracy is not None else None
    location.remaining_distance_meters = route["distance_meters"] if route else None
    location.remaining_duration_seconds = route["duration_seconds"] if route else None
    location.route_polyline = route["route_polyline"] if route else None
    location.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    return success_response({
        "location": location.to_dict(),
        "route_error": route_error,
    }, "Delivery location updated")


@trips_bp.get("/trips/history")
@jwt_required()
def history():
    return list_trips()


@trips_bp.get("/driver/delivery-quests")
@jwt_required()
@require_approved_driver
def delivery_quests():
    user, driver = _current_driver()
    if not user or user.role != "driver" or not driver:
        return error_response("not_found", "Driver profile not found", 404)
    if driver.verification_status != "approved":
        return error_response("forbidden", "Only approved drivers can browse delivery quests.", 403)
    category = normalize_vehicle_category(driver.vehicle_category)
    if category is None:
        return error_response("vehicle_required", "A verified vehicle category is required to browse delivery quests.", 403)
    query = Trip.query.filter(
        Trip.trip_status == "available",
        Trip.driver_id.is_(None),
        Trip.order_type == "parcel",
        Trip.parcel_weight_kg <= maximum_vehicle_weight_kg(category),
        or_(Trip.required_vehicle_category.is_(None), Trip.required_vehicle_category == category),
    ).order_by(Trip.quest_published_at.desc(), Trip.created_at.desc())
    page, per_page = _pagination_args()
    if page is None:
        return error_response("validation_error", "Page values must be whole numbers.", 400)
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    can_accept = driver.availability_status == "online" and not _has_active_trip(driver.id)
    items = []
    for trip in pagination.items:
        if can_carry_parcel(driver, trip):
            safe_trip = _safe_driver_trip(trip, driver.id)
            safe_trip["can_accept"] = can_accept
            items.append(safe_trip)
    return success_response({
        "items": items,
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
    })


@trips_bp.post("/driver/delivery-quests/<int:trip_id>/accept")
@jwt_required()
@require_approved_driver
def accept_delivery_quest(trip_id):
    user, driver = _current_driver()
    if not user or user.role != "driver" or not driver:
        return error_response("not_found", "Driver profile not found", 404)
    if driver.verification_status != "approved":
        return error_response("forbidden", "Only approved drivers can accept delivery quests.", 403)
    locked_driver = Driver.query.filter_by(id=driver.id).with_for_update().first()
    if not locked_driver or locked_driver.availability_status != "online":
        return error_response("driver_offline", "Go online before accepting a delivery quest.", 409)
    if _has_active_trip(locked_driver.id):
        return error_response("active_delivery", "Complete your current delivery before accepting another.", 409)
    trip = Trip.query.filter_by(id=trip_id, order_type="parcel").with_for_update().first()
    if not trip or trip.trip_status != "available" or trip.driver_id is not None:
        return error_response("not_available", "This delivery quest has already been claimed.", 409)
    if trip.agreed_delivery_fee_ksh is None or not can_carry_parcel(locked_driver, trip):
        return error_response("vehicle_capacity", "Your approved vehicle does not match this parcel.", 409)

    now = datetime.now(timezone.utc)
    claim = db.session.execute(
        update(Trip)
        .where(
            Trip.id == trip.id,
            Trip.order_type == "parcel",
            Trip.trip_status == "available",
            Trip.driver_id.is_(None),
        )
        .values(
            driver_id=locked_driver.id,
            vehicle_id=locked_driver.vehicle_id,
            trip_status="driver_assigned",
            confirmed_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if claim.rowcount != 1:
        db.session.rollback()
        return error_response("not_available", "This delivery quest has already been claimed.", 409)

    trip.driver_id = locked_driver.id
    trip.vehicle_id = locked_driver.vehicle_id
    trip.confirmed_at = now
    record_trip_status(trip, "driver_assigned", user.id)
    locked_driver.availability_status = "busy"
    if trip.customer_id:
        _notify_marketplace(
            trip.customer_id,
            "A driver accepted your delivery",
            f"A verified driver accepted delivery {trip.order_reference}.",
            "quest.driver_assigned",
            trip,
        )
    _notify_marketplace(
        locked_driver.user_id,
        "Delivery quest accepted",
        f"You accepted delivery {trip.order_reference}.",
        "quest.accepted",
        trip,
    )
    db.session.commit()
    return success_response({"trip": trip.to_dict()}, "Delivery quest accepted")


@trips_bp.post("/driver/trips/<int:trip_id>/negotiate")
@jwt_required()
@require_approved_driver
def start_negotiation(trip_id):
    user, driver = _current_driver()
    if not user or user.role != "driver" or not driver:
        return error_response("not_found", "Driver profile not found", 404)
    if driver.verification_status != "approved":
        return error_response("forbidden", "Only approved drivers can make delivery offers.", 403)
    if driver.availability_status != "online":
        return error_response("driver_offline", "Go online before making a delivery offer.", 409)
    trip = Trip.query.filter_by(id=trip_id, order_type="parcel").with_for_update().first()
    if not trip or trip.trip_status != "requested" or trip.driver_id is not None:
        return error_response("not_available", "This delivery is no longer available.", 409)
    if not can_carry_parcel(driver, trip):
        return error_response("vehicle_capacity", "This parcel exceeds your vehicle's capacity.", 409)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A driver offer is required.", 400)
    amount = data.get("amount_ksh")
    if not amount_within_delivery_bounds(amount, trip.minimum_delivery_fee_ksh, trip.maximum_delivery_fee_ksh):
        return error_response(
            "price_out_of_range",
            f"Offers must be between KSh {trip.minimum_delivery_fee_ksh} and KSh {trip.maximum_delivery_fee_ksh}.",
            400,
        )
    if Negotiation.query.filter_by(trip_id=trip.id, driver_id=driver.id).first():
        return error_response("negotiation_exists", "You already have a negotiation for this delivery.", 409)
    negotiation = Negotiation(
        trip_id=trip.id,
        driver_id=driver.id,
        sender_id=trip.customer_id,
        status="open",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    db.session.add(negotiation)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return error_response("negotiation_exists", "You already have a negotiation for this delivery.", 409)
    base = Negotiation.query.filter_by(trip_id=trip.id, driver_id=None).first()
    if base and base.offers:
        original = base.offers[-1]
        db.session.add(NegotiationOffer(
            negotiation_id=negotiation.id,
            offered_by=original.offered_by,
            recipient_role="driver",
            amount_cents=original.amount_cents,
            message=original.message,
            status="superseded",
        ))
    offer = create_offer(
        negotiation,
        offered_by="driver",
        recipient_role="customer",
        amount_ksh=amount,
        message=clean_offer_message(data.get("message")),
    )
    if trip.customer_id:
        _notify_marketplace(
            trip.customer_id,
            "New delivery offer",
            "A driver submitted an offer for your parcel.",
            "negotiation.offer_received",
            trip,
        )
    db.session.commit()
    return success_response({"negotiation_id": negotiation.id, "offer_id": offer.id}, "Offer submitted", 201)


@trips_bp.post("/driver/trips/<int:trip_id>/accept-offer")
@jwt_required()
@require_approved_driver
def accept_customer_offer(trip_id):
    user, driver = _current_driver()
    if not user or user.role != "driver" or not driver:
        return error_response("not_found", "Driver profile not found", 404)
    if driver.verification_status != "approved":
        return error_response("forbidden", "Only approved drivers can accept delivery offers.", 403)
    if driver.availability_status != "online":
        return error_response("driver_offline", "Go online before accepting a delivery offer.", 409)
    trip = Trip.query.filter_by(id=trip_id, order_type="parcel").with_for_update().first()
    if not trip or trip.trip_status != "requested" or trip.driver_id is not None:
        return error_response("not_available", "This delivery is no longer available.", 409)
    if not can_carry_parcel(driver, trip):
        return error_response("vehicle_capacity", "This parcel exceeds your vehicle's capacity.", 409)
    if Negotiation.query.filter_by(trip_id=trip.id, driver_id=driver.id).first():
        return error_response("negotiation_exists", "You already have a negotiation for this delivery.", 409)
    base = Negotiation.query.filter_by(trip_id=trip.id, driver_id=None).with_for_update().first()
    if not base or not base.offers:
        return error_response("not_available", "There is no customer offer to accept.", 409)
    if negotiation_is_expired(base):
        db.session.commit()
        return error_response("offer_expired", "The customer offer has expired.", 409)
    customer_offer = base.offers[-1]
    if customer_offer.status != "pending" or customer_offer.recipient_role != "driver":
        return error_response("not_available", "The customer offer is no longer available.", 409)

    negotiation = Negotiation(
        trip_id=trip.id,
        driver_id=driver.id,
        sender_id=trip.customer_id,
        status="agreed",
        current_offer_cents=customer_offer.amount_cents,
        expires_at=base.expires_at,
    )
    db.session.add(negotiation)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return error_response("negotiation_exists", "You already have a negotiation for this delivery.", 409)
    accepted_offer = NegotiationOffer(
        negotiation_id=negotiation.id,
        offered_by="sender",
        recipient_role="driver",
        amount_cents=customer_offer.amount_cents,
        message=customer_offer.message,
        status="accepted",
        responded_by_role="driver",
    )
    db.session.add(accepted_offer)
    trip.agreed_delivery_fee_ksh = customer_offer.amount_cents // 100
    trip.fare_amount_cents = customer_offer.amount_cents
    trip.negotiation_status = "agreed"
    if trip.customer_id:
        _notify_marketplace(
            trip.customer_id,
            "Driver accepted your price",
            "Confirm the agreed price and publish the delivery quest.",
            "negotiation.price_agreed",
            trip,
        )
    db.session.commit()
    return success_response({
        "negotiation_id": negotiation.id,
        "offer_id": accepted_offer.id,
        "negotiation": serialize_negotiation(negotiation),
    }, "Customer offer accepted; customer confirmation is required", 201)


@trips_bp.post("/driver/negotiations/<int:negotiation_id>/respond")
@jwt_required()
@require_approved_driver
def respond_driver_negotiation(negotiation_id):
    user, driver = _current_driver()
    if not user or user.role != "driver" or not driver:
        return error_response("not_found", "Driver profile not found", 404)
    if driver.verification_status != "approved":
        return error_response("forbidden", "Only approved drivers can respond to offers.", 403)
    negotiation = Negotiation.query.filter_by(id=negotiation_id, driver_id=driver.id).with_for_update().first()
    trip = db.session.query(Trip).filter_by(id=negotiation.trip_id).with_for_update().first() if negotiation else None
    data = request.get_json(silent=True)
    if not negotiation or not trip:
        return error_response("not_found", "Negotiation not found.", 404)
    if not isinstance(data, dict) or data.get("action") not in ("accept", "counteroffer", "reject"):
        return error_response("validation_error", "A valid negotiation action is required.", 400)
    if trip.trip_status != "requested" or trip.driver_id is not None or negotiation.status != "open" or not negotiation.offers:
        return error_response("not_available", "This negotiation is no longer open.", 409)
    if negotiation_is_expired(negotiation):
        db.session.commit()
        return error_response("offer_expired", "This offer has expired.", 409)
    offer = negotiation.offers[-1]
    if offer.status != "pending" or offer.recipient_role != "driver":
        return error_response("not_available", "The current offer is not awaiting your response.", 409)
    action = data["action"]
    new_offer = None
    if action == "counteroffer":
        amount = data.get("amount_ksh")
        if not amount_within_delivery_bounds(amount, trip.minimum_delivery_fee_ksh, trip.maximum_delivery_fee_ksh):
            return error_response("price_out_of_range", price_range_message(trip), 400)
        offer.status = "superseded"
        new_offer = create_offer(
            negotiation,
            offered_by="driver",
            recipient_role="customer",
            amount_ksh=amount,
            message=clean_offer_message(data.get("message")),
        )
    elif action == "reject":
        offer.status = "declined"
        offer.responded_by_role = "driver"
        negotiation.status = "rejected"
    else:
        offer.status = "accepted"
        offer.responded_by_role = "driver"
        negotiation.status = "agreed"
        trip.agreed_delivery_fee_ksh = offer.amount_cents // 100
        trip.fare_amount_cents = offer.amount_cents
        trip.negotiation_status = "agreed"
    if trip.customer_id:
        _notify_marketplace(
            trip.customer_id,
            "Driver responded",
            "A driver responded to your parcel offer.",
            "negotiation.response",
            trip,
        )
    db.session.commit()
    return success_response({
        "negotiation": serialize_negotiation(negotiation),
        "trip": trip.to_dict(),
        "offer_id": new_offer.id if new_offer else offer.id,
    }, "Negotiation updated")


@trips_bp.get("/driver/negotiations")
@jwt_required()
@require_approved_driver
def driver_negotiations():
    user, driver = _current_driver()
    if not user or user.role != "driver" or not driver:
        return error_response("not_found", "Driver profile not found", 404)
    negotiations = Negotiation.query.filter_by(driver_id=driver.id).order_by(Negotiation.updated_at.desc()).all()
    items = []
    for negotiation in negotiations:
        trip = negotiation.trip
        items.append({
            "id": negotiation.id,
            "trip_id": negotiation.trip_id,
            "status": negotiation.status,
            "current_offer_cents": negotiation.current_offer_cents,
            "negotiation": serialize_negotiation(negotiation),
            "trip": trip.to_dict() if trip.driver_id == driver.id else _safe_driver_trip(trip, driver.id),
        })
    return success_response(items)


def _safe_driver_trip(trip, driver_id):
    result = trip.to_dict()
    result["customer_id"] = None
    for field in (
        "sender_name",
        "sender_phone",
        "recipient_name",
        "recipient_phone",
        "pickup_instructions",
        "delivery_instructions",
    ):
        result[field] = None
    result["has_negotiation"] = Negotiation.query.filter_by(
        trip_id=trip.id,
        driver_id=driver_id,
    ).first() is not None
    return result


def _has_active_trip(driver_id):
    return Trip.query.filter(
        Trip.driver_id == driver_id,
        Trip.trip_status.in_(
            ("accepted", "arrived", "driver_assigned", "pickup_in_progress", "picked_up", "in_transit", "in_progress", "delivered")
        ),
    ).first() is not None


def _notify_marketplace(user_id, title, message, event_type, trip):
    create_notification(
        user_id,
        event_type,
        title,
        message,
        resource_type="parcel",
        resource_id=trip.id,
        payload={"order_reference": trip.order_reference},
    )


def _pagination_args():
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", 20))))
    except (TypeError, ValueError):
        return None, None
    return page, per_page
