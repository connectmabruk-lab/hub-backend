from datetime import datetime, timedelta, timezone
from flask import Blueprint, request, g
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import or_, update
from sqlalchemy.exc import IntegrityError
from app.extensions import db
from app.models.driver import Driver
from app.models.user import User
from app.models.trip import Trip
from app.utils.responses import success_response, error_response, paginate
from app.security.decorators import require_driver, require_approved_driver
from app.models.negotiation import Negotiation, NegotiationOffer
from app.services.delivery_pricing import amount_within_delivery_bounds
from app.services.negotiation_service import create_offer, record_trip_status, serialize_negotiation
from app.services.notification_service import create_notification
from app.services.vehicle_capacity import (
    can_carry_parcel,
    maximum_vehicle_weight_kg,
    normalize_vehicle_category,
)

trips_bp = Blueprint("trips", __name__)


def _current_driver():
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    return user, user.driver if user else None


@trips_bp.get("/trips")
@jwt_required()
@require_driver
def list_trips():
    _, driver = _current_driver()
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
    _, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    trip = db.session.get(Trip, trip_id)
    if not trip or trip.driver_id != driver.id:
        return error_response("not_found", "Trip not found", 404)
    return success_response({"trip": trip.to_dict()})


@trips_bp.post("/trips/<int:trip_id>/accept")
@jwt_required()
@require_approved_driver
def accept_trip(trip_id):
    trip = db.session.get(Trip, trip_id)
    if not trip or trip.order_type != "parcel":
        return error_response("not_found", "Delivery request not found", 404)
    return error_response(
        "negotiation_required",
        "Submit an offer first. A customer must confirm the driver before assignment.",
        409,
    )


@trips_bp.patch("/trips/<int:trip_id>/status")
@jwt_required()
@require_approved_driver
def update_trip_status(trip_id):
    user = g.current_user
    trip = Trip.query.filter_by(id=trip_id, driver_id=user.driver.id).with_for_update().first()
    if not trip or trip.order_type != "parcel":
        return error_response("not_found", "Delivery not found", 404)
    data = request.get_json(silent=True) or {}
    new_status = data.get("trip_status")
    allowed_transitions = {
        "driver_assigned": {"pickup_in_progress"},
        "pickup_in_progress": {"picked_up"},
        "accepted": {"arrived"},
        "arrived": {"picked_up"},
        "picked_up": {"in_transit", "in_progress"},
        "in_transit": {"delivered"},
        "in_progress": {"completed"},
        "delivered": {"completed"},
    }
    if new_status not in allowed_transitions.get(trip.trip_status, set()):
        return error_response("invalid_transition", "This delivery status transition is not allowed", 409)
    record_trip_status(trip, new_status, user.id)
    db.session.commit()
    return success_response({"trip": trip.to_dict()}, "Delivery status updated")


@trips_bp.get("/trips/history")
@jwt_required()
def history():
    return list_trips()


@trips_bp.get("/driver/opportunities")
@jwt_required()
@require_driver
def driver_opportunities():
    user = g.current_user
    category = normalize_vehicle_category(user.driver.vehicle_category)
    query = Trip.query.filter(
        Trip.trip_status == "requested",
        Trip.driver_id.is_(None),
        Trip.order_type == "parcel",
        Trip.parcel_weight_kg <= maximum_vehicle_weight_kg(user.driver.vehicle_category),
        or_(Trip.required_vehicle_category.is_(None), Trip.required_vehicle_category == category),
    ).order_by(Trip.created_at.desc())
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", 20))))
    except ValueError:
        page, per_page = 1, 20
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    return success_response({
        "items": [_safe_driver_trip(trip, user.driver.id) for trip in pagination.items],
        "page": page,
        "per_page": per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
    })


@trips_bp.get("/trips/available")
@jwt_required()
@require_driver
def available_trips():
    user = g.current_user
    category = normalize_vehicle_category(user.driver.vehicle_category)
    query = Trip.query.filter(
        Trip.trip_status == "requested",
        Trip.driver_id.is_(None),
        Trip.order_type == "parcel",
        Trip.parcel_weight_kg <= maximum_vehicle_weight_kg(user.driver.vehicle_category),
        or_(Trip.required_vehicle_category.is_(None), Trip.required_vehicle_category == category),
    ).order_by(Trip.created_at.desc())
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", 20))))
    except ValueError:
        page, per_page = 1, 20
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    return success_response({
        "items": [_safe_driver_trip(trip, user.driver.id) for trip in pagination.items],
        "page": page,
        "per_page": per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
    })


@trips_bp.get("/driver/delivery-quests")
@jwt_required()
@require_approved_driver
def delivery_quests():
    user = g.current_user
    driver = user.driver
    category = normalize_vehicle_category(driver.vehicle_category)
    if category is None:
        return error_response("vehicle_required", "A verified vehicle category is required to browse delivery quests", 403)

    query = Trip.query.filter(
        Trip.trip_status == "available",
        Trip.driver_id.is_(None),
        Trip.order_type == "parcel",
        Trip.parcel_weight_kg <= maximum_vehicle_weight_kg(category),
        or_(Trip.required_vehicle_category.is_(None), Trip.required_vehicle_category == category),
    ).order_by(Trip.quest_published_at.desc(), Trip.created_at.desc())
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", 20))))
    except ValueError:
        page, per_page = 1, 20
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    has_active_trip = _has_active_trip(driver.id)
    return success_response({
        "items": [
            {
                **_safe_driver_trip(trip, driver.id),
                "can_accept": driver.availability_status == "online" and not has_active_trip,
            }
            for trip in pagination.items
            if can_carry_parcel(driver, trip)
        ],
        "page": page,
        "per_page": per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
    })


@trips_bp.post("/driver/delivery-quests/<int:trip_id>/accept")
@jwt_required()
@require_approved_driver
def accept_delivery_quest(trip_id):
    user = g.current_user
    driver = Driver.query.filter_by(id=user.driver.id).with_for_update().first()
    if not driver or driver.availability_status != "online":
        return error_response("driver_offline", "Go online before accepting a delivery quest", 409)
    if _has_active_trip(driver.id):
        return error_response("active_delivery", "Complete your current delivery before accepting another", 409)

    trip = Trip.query.filter_by(
        id=trip_id,
        order_type="parcel",
    ).with_for_update().first()
    if not trip or trip.trip_status != "available" or trip.driver_id is not None:
        return error_response("not_available", "This delivery quest has already been claimed", 409)
    if trip.agreed_delivery_fee_ksh is None or not can_carry_parcel(driver, trip):
        return error_response("vehicle_capacity", "Your approved vehicle does not match this parcel", 409)

    now = datetime.now(timezone.utc)
    claimed = db.session.execute(
        update(Trip)
        .where(
            Trip.id == trip.id,
            Trip.order_type == "parcel",
            Trip.trip_status == "available",
            Trip.driver_id.is_(None),
        )
        .values(
            driver_id=driver.id,
            vehicle_id=driver.vehicle_id,
            trip_status="driver_assigned",
            confirmed_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.session.rollback()
        return error_response("not_available", "This delivery quest has already been claimed", 409)

    trip.driver_id = driver.id
    trip.confirmed_at = now
    record_trip_status(trip, "driver_assigned", user.id)
    driver.availability_status = "busy"
    if trip.sender_id:
        create_notification(
            trip.sender_id,
            "quest.driver_assigned",
            "A driver accepted your delivery",
            f"A verified driver accepted delivery {trip.order_reference}.",
            resource_type="parcel",
            resource_id=trip.id,
            payload={"order_reference": trip.order_reference},
        )
    create_notification(
        driver.user_id,
        "quest.accepted",
        "Delivery quest accepted",
        f"You accepted delivery {trip.order_reference}.",
        resource_type="parcel",
        resource_id=trip.id,
        payload={"order_reference": trip.order_reference},
    )
    db.session.commit()
    return success_response({"trip": trip.to_dict()}, "Delivery quest accepted")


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
    if user.driver.availability_status != "online":
        return error_response("driver_offline", "Go online before making a delivery offer", 409)
    trip = Trip.query.filter_by(id=trip_id, order_type="parcel").with_for_update().first()
    if not trip or trip.trip_status != "requested" or trip.driver_id is not None:
        return error_response("not_available", "This delivery is no longer available", 409)
    if not can_carry_parcel(user.driver, trip):
        return error_response("vehicle_capacity", "This parcel exceeds your vehicle’s weight capacity", 409)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A driver offer is required", 400)
    amount = data.get("amount_ksh")
    if amount is None and isinstance(data.get("amount_cents"), int) and data["amount_cents"] % 100 == 0:
        amount = data["amount_cents"] // 100
    if not amount_within_delivery_bounds(amount, trip.minimum_delivery_fee_ksh, trip.maximum_delivery_fee_ksh):
        return error_response(
            "price_out_of_range",
            f"Offers must be between KSh {trip.minimum_delivery_fee_ksh} and KSh {trip.maximum_delivery_fee_ksh}",
            400,
        )
    negotiation = Negotiation.query.filter_by(trip_id=trip.id, driver_id=user.driver.id).first()
    if negotiation:
        return error_response("negotiation_exists", "You already have a negotiation for this delivery", 409)
    negotiation = Negotiation(
        trip_id=trip.id,
        driver_id=user.driver.id,
        sender_id=trip.sender_id,
        status="open",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    db.session.add(negotiation)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        existing = Negotiation.query.filter_by(trip_id=trip.id, driver_id=user.driver.id).first()
        if existing:
            return error_response("negotiation_exists", "You already have a negotiation for this delivery", 409)
        raise
    base_negotiation = Negotiation.query.filter_by(trip_id=trip.id, driver_id=None).first()
    if base_negotiation and base_negotiation.offers:
        original_offer = base_negotiation.offers[-1]
        db.session.add(NegotiationOffer(
            negotiation_id=negotiation.id,
            offered_by=original_offer.offered_by,
            recipient_role="driver",
            amount_cents=original_offer.amount_cents,
            message=original_offer.message,
            status="superseded",
        ))
    offer = create_offer(
        negotiation,
        offered_by="driver",
        recipient_role="customer",
        amount_ksh=amount,
        message=_message(data.get("message")),
    )
    if trip.sender_id:
        create_notification(
            trip.sender_id,
            "negotiation.offer_received",
            "New delivery offer",
            "A driver submitted an offer for your parcel.",
            resource_type="parcel",
            resource_id=trip.id,
            payload={"order_reference": trip.order_reference},
        )
    db.session.commit()
    return success_response({"negotiation_id": negotiation.id, "offer_id": offer.id}, "Offer submitted", 201)


@trips_bp.post("/driver/trips/<int:trip_id>/accept-offer")
@jwt_required()
@require_approved_driver
def accept_customer_offer(trip_id):
    user = g.current_user
    if user.driver.availability_status != "online":
        return error_response("driver_offline", "Go online before accepting a delivery offer", 409)
    trip = Trip.query.filter_by(id=trip_id, order_type="parcel").with_for_update().first()
    if not trip or trip.trip_status != "requested" or trip.driver_id is not None:
        return error_response("not_available", "This delivery is no longer available", 409)
    if not can_carry_parcel(user.driver, trip):
        return error_response("vehicle_capacity", "This parcel exceeds your vehicle’s weight capacity", 409)
    if Negotiation.query.filter_by(trip_id=trip.id, driver_id=user.driver.id).first():
        return error_response("negotiation_exists", "You already have a negotiation for this delivery", 409)
    base = Negotiation.query.filter_by(trip_id=trip.id, driver_id=None).first()
    if not base or not base.offers:
        return error_response("not_available", "There is no customer offer to accept", 409)
    if _negotiation_expired(base):
        db.session.commit()
        return error_response("offer_expired", "The customer offer has expired", 409)
    customer_offer = base.offers[-1]
    if customer_offer.status != "pending" or customer_offer.recipient_role != "driver":
        return error_response("not_available", "The customer offer is no longer available", 409)

    negotiation = Negotiation(
        trip_id=trip.id,
        driver_id=user.driver.id,
        sender_id=trip.sender_id,
        status="agreed",
        current_offer_cents=customer_offer.amount_cents,
        expires_at=base.expires_at,
    )
    db.session.add(negotiation)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        existing = Negotiation.query.filter_by(trip_id=trip.id, driver_id=user.driver.id).first()
        if existing:
            return error_response("negotiation_exists", "You already have a negotiation for this delivery", 409)
        raise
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
    if trip.sender_id:
        _notify(trip.sender_id, "Driver accepted your price", "Confirm the agreed price and publish the delivery quest.", "negotiation.price_agreed", trip)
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
    user = g.current_user
    negotiation = Negotiation.query.filter_by(id=negotiation_id, driver_id=user.driver.id).with_for_update().first()
    if not negotiation:
        return error_response("not_found", "Negotiation not found", 404)
    trip = Trip.query.filter_by(id=negotiation.trip_id).with_for_update().first()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A negotiation action is required", 400)
    action = data.get("action")
    if action not in ("accept", "counteroffer", "reject"):
        return error_response("validation_error", "Invalid negotiation action", 400)
    if (
        not trip
        or trip.trip_status != "requested"
        or trip.driver_id is not None
        or negotiation.status != "open"
        or not negotiation.offers
    ):
        return error_response("not_available", "This negotiation is no longer open", 409)
    if _negotiation_expired(negotiation):
        db.session.commit()
        return error_response("offer_expired", "This offer has expired", 409)
    offer = negotiation.offers[-1]
    if offer.status != "pending" or offer.recipient_role != "driver":
        return error_response("not_available", "The current offer is not awaiting your response", 409)

    if action == "counteroffer":
        amount = data.get("amount_ksh")
        if not amount_within_delivery_bounds(amount, trip.minimum_delivery_fee_ksh, trip.maximum_delivery_fee_ksh):
            return error_response(
                "price_out_of_range",
                f"Offers must be between KSh {trip.minimum_delivery_fee_ksh} and KSh {trip.maximum_delivery_fee_ksh}",
                400,
            )
        offer.status = "superseded"
        new_offer = create_offer(
            negotiation,
            offered_by="driver",
            recipient_role="customer",
            amount_ksh=amount,
            message=_message(data.get("message")),
        )
    elif action == "reject":
        offer.status = "declined"
        offer.responded_by_role = "driver"
        negotiation.status = "rejected"
        new_offer = None
    else:
        offer.status = "accepted"
        offer.responded_by_role = "driver"
        negotiation.status = "agreed"
        trip.agreed_delivery_fee_ksh = offer.amount_cents // 100
        trip.fare_amount_cents = offer.amount_cents
        new_offer = None

    if trip.sender_id:
        _notify(trip.sender_id, "Driver responded", "A driver responded to your parcel offer.", "negotiation.response", trip)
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
    user = g.current_user
    negotiations = Negotiation.query.filter_by(driver_id=user.driver.id).order_by(Negotiation.updated_at.desc()).all()
    result = []
    for negotiation in negotiations:
        trip = negotiation.trip
        result.append({
            "id": negotiation.id,
            "trip_id": negotiation.trip_id,
            "status": negotiation.status,
            "current_offer_cents": negotiation.current_offer_cents,
            "negotiation": serialize_negotiation(negotiation),
            "trip": trip.to_dict() if trip.driver_id == user.driver.id else _safe_driver_trip(trip, user.driver.id),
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
    negotiation = Negotiation.query.filter_by(id=negotiation_id, sender_id=user.id).with_for_update().first()
    if not negotiation or negotiation.sender_id != user.id:
        return error_response("not_found", "Negotiation not found", 404)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A negotiation action is required", 400)
    action = data.get("action")
    if action == "counter":
        action = "counteroffer"
    if action not in ("accept", "counteroffer", "reject"):
        return error_response("validation_error", "Invalid negotiation action", 400)
    trip = db.session.query(Trip).filter(Trip.id == negotiation.trip_id).with_for_update().first()
    if not trip or trip.trip_status != "requested" or trip.driver_id is not None or negotiation.status != "open":
        return error_response("not_available", "This delivery is no longer available", 409)
    if _negotiation_expired(negotiation):
        db.session.commit()
        return error_response("offer_expired", "This offer has expired", 409)
    offer = negotiation.offers[-1] if negotiation.offers else None
    if not offer or offer.status != "pending" or offer.recipient_role != "customer" or offer.offered_by != "driver":
        return error_response("not_available", "The current offer is not awaiting your response", 409)
    if action == "counteroffer":
        amount = data.get("amount_ksh")
        if amount is None and isinstance(data.get("amount_cents"), int) and data["amount_cents"] % 100 == 0:
            amount = data["amount_cents"] // 100
        if not amount_within_delivery_bounds(amount, trip.minimum_delivery_fee_ksh, trip.maximum_delivery_fee_ksh):
            return error_response(
                "price_out_of_range",
                f"Offers must be between KSh {trip.minimum_delivery_fee_ksh} and KSh {trip.maximum_delivery_fee_ksh}",
                400,
            )
        offer.status = "superseded"
        create_offer(
            negotiation,
            offered_by="sender",
            recipient_role="driver",
            amount_ksh=amount,
            message=_message(data.get("message")),
        )
    elif action == "reject":
        offer.status = "declined"
        offer.responded_by_role = "sender"
        negotiation.status = "rejected"
        if negotiation.driver:
            _notify(negotiation.driver.user_id, "Offer declined", "The customer declined your delivery offer.", "negotiation.offer_declined", trip)
    else:
        offer.status = "accepted"
        offer.responded_by_role = "sender"
        negotiation.status = "agreed"
        trip.agreed_delivery_fee_ksh = offer.amount_cents // 100
        trip.fare_amount_cents = offer.amount_cents
        if negotiation.driver:
            _notify(
                negotiation.driver.user_id,
                "Offer accepted",
                "The customer accepted your price. Publish the request as a delivery quest when ready.",
                "negotiation.price_agreed",
                trip,
            )
    db.session.commit()
    return success_response({
        "negotiation": serialize_negotiation(negotiation),
        "trip": trip.to_dict(),
    }, "Negotiation updated")


def _safe_driver_trip(trip, driver_id):
    result = trip.to_dict()
    result.update({
        "sender_name": None,
        "sender_phone": None,
        "recipient_name": None,
        "recipient_phone": None,
        "pickup_instructions": None,
        "delivery_instructions": None,
    })
    result["has_negotiation"] = Negotiation.query.filter_by(
        trip_id=trip.id,
        driver_id=driver_id,
    ).first() is not None
    result["proposed_price_ksh"] = trip.proposed_price_ksh
    return result


def _has_active_trip(driver_id):
    return Trip.query.filter(
        Trip.driver_id == driver_id,
        Trip.trip_status.in_(
            (
                "accepted",
                "arrived",
                "driver_assigned",
                "pickup_in_progress",
                "picked_up",
                "in_transit",
                "in_progress",
                "delivered",
            )
        ),
    ).first() is not None


def _negotiation_expired(negotiation):
    if not negotiation.expires_at:
        return False
    expires_at = negotiation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at > datetime.now(timezone.utc):
        return False
    negotiation.status = "expired"
    if negotiation.offers and negotiation.offers[-1].status == "pending":
        negotiation.offers[-1].status = "expired"
    return True


def _message(value):
    if value is None:
        return None
    if not isinstance(value, str):
        return None
    return value.strip()[:1000] or None


def _notify(user_id, title, message, event_type="negotiation.update", trip=None):
    create_notification(
        user_id,
        event_type,
        title,
        message,
        resource_type="parcel",
        resource_id=trip.id if trip else None,
        payload={"order_reference": trip.order_reference} if trip else None,
    )
