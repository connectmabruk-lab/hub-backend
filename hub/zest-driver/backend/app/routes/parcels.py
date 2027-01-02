import hashlib
import math
import secrets
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.negotiation import Negotiation
from app.models.trip import DeliveryQuote, DeliveryStatusHistory, Trip
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.delivery_pricing import amount_within_delivery_bounds
from app.services.negotiation_service import create_offer, record_trip_status, serialize_negotiation
from app.services.notification_service import create_notification, notify_eligible_drivers
from app.services.vehicle_capacity import maximum_vehicle_weight_kg
from app.utils.responses import error_response, success_response
from app.utils.validators import validate_phone

parcels_bp = Blueprint("parcels", __name__)

PARCEL_CATEGORIES = {
    "documents",
    "small_package",
    "medium_package",
    "large_package",
    "electronics",
    "fragile",
    "clothing",
    "food",
    "other",
}
VEHICLE_CATEGORIES = {"bicycle", "motorbike", "van", "truck"}


@parcels_bp.post("/customer/orders")
@jwt_required()
def create_parcel_order():
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer access required", 403)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A parcel request body is required", 400)
    idempotency_key = data.get("idempotency_key")
    if not isinstance(idempotency_key, str) or not 8 <= len(idempotency_key) <= 100:
        return error_response("validation_error", "A valid idempotency key is required", 400)

    existing = Trip.query.filter_by(sender_id=user.id, idempotency_key=idempotency_key).first()
    if existing:
        return success_response(_order_payload(existing), "Delivery request already received")

    pickup_place_id = data.get("pickup_place_id")
    destination_place_id = data.get("destination_place_id")
    quote_token = data.get("quote_token")
    if (
        not isinstance(pickup_place_id, str)
        or not isinstance(destination_place_id, str)
        or not isinstance(quote_token, str)
        or not pickup_place_id
        or not destination_place_id
        or pickup_place_id == destination_place_id
    ):
        return error_response("validation_error", "A valid route quote is required", 400)

    token_hash = hashlib.sha256(quote_token.encode("utf-8")).hexdigest()
    quote = DeliveryQuote.query.filter_by(
        sender_id=user.id,
        token_hash=token_hash,
        pickup_place_id=pickup_place_id,
        destination_place_id=destination_place_id,
    ).with_for_update().first()
    if not quote:
        return error_response("invalid_quote", "The route quote is invalid or belongs to another customer", 400)
    if quote.used_at is not None or _as_utc(quote.expires_at) <= datetime.now(timezone.utc):
        return error_response("quote_expired", "Recalculate the route before placing your order", 409)

    category = data.get("parcel_category")
    if not isinstance(category, str) or category not in PARCEL_CATEGORIES:
        return error_response("validation_error", "Choose a valid parcel category", 400)
    try:
        weight = Decimal(str(data.get("parcel_weight_kg")))
    except (InvalidOperation, TypeError, ValueError):
        return error_response("validation_error", "Enter a valid parcel weight", 400)
    if not weight.is_finite() or weight <= 0 or weight > 1000:
        return error_response("validation_error", "Parcel weight must be greater than zero and no more than 1,000 kg", 400)
    required_vehicle_category = data.get("required_vehicle_category")
    if required_vehicle_category is not None and (
        not isinstance(required_vehicle_category, str)
        or required_vehicle_category not in VEHICLE_CATEGORIES
    ):
        return error_response("validation_error", "Choose a valid required vehicle category", 400)
    if (
        required_vehicle_category
        and weight > maximum_vehicle_weight_kg(required_vehicle_category)
    ):
        return error_response("vehicle_capacity", "The parcel is too heavy for the selected vehicle category", 400)

    proposed_price = data.get("proposed_price_ksh")
    if not amount_within_delivery_bounds(
        proposed_price,
        quote.minimum_delivery_fee_ksh,
        quote.maximum_delivery_fee_ksh,
    ):
        return error_response(
            "price_out_of_range",
            f"Your offer must be between KSh {quote.minimum_delivery_fee_ksh} and KSh {quote.maximum_delivery_fee_ksh}",
            400,
        )

    values = {}
    for field, limit in (
        ("sender_name", 255),
        ("sender_phone", 50),
        ("recipient_name", 255),
        ("recipient_phone", 50),
        ("delivery_instructions", 4000),
    ):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
            return error_response("validation_error", f"Enter a valid {field.replace('_', ' ')}", 400)
        values[field] = value.strip()
    if not validate_phone(values["sender_phone"]) or not validate_phone(values["recipient_phone"]):
        return error_response("validation_error", "Enter valid Kenyan phone numbers", 400)

    optional_values = {}
    for field, limit in (
        ("parcel_description", 4000),
        ("pickup_instructions", 4000),
        ("parcel_photo_url", 1000),
    ):
        value = data.get(field)
        if value is not None and not isinstance(value, str):
            return error_response("validation_error", f"Invalid {field.replace('_', ' ')}", 400)
        if value and len(value.strip()) > limit:
            return error_response("validation_error", f"{field.replace('_', ' ').capitalize()} is too long", 400)
        optional_values[field] = value.strip() if value else None
    is_fragile = data.get("is_fragile")
    if not isinstance(is_fragile, bool):
        return error_response("validation_error", "Fragile handling must be selected explicitly", 400)
    is_fragile = is_fragile or category == "fragile"

    pickup = quote.pickup
    destination = quote.destination
    if not _valid_location(pickup) or not _valid_location(destination):
        return error_response("invalid_quote", "The route quote has incomplete location details", 409)

    required_vehicle = None
    if required_vehicle_category:
        required_vehicle = Vehicle.query.filter_by(
            vehicle_type=required_vehicle_category,
            is_active=True,
            status="active",
        ).first()

    trip = Trip(
        sender_id=user.id,
        order_type="parcel",
        order_reference=f"DH-{secrets.token_hex(6).upper()}",
        idempotency_key=idempotency_key,
        delivery_quote_id=quote.id,
        pickup_location=pickup["address"],
        destination=destination["address"],
        pickup_latitude=pickup["latitude"],
        pickup_longitude=pickup["longitude"],
        destination_latitude=destination["latitude"],
        destination_longitude=destination["longitude"],
        trip_status="requested",
        fare_amount_cents=proposed_price * 100,
        route_distance_meters=quote.distance_meters,
        distance_miles=quote.distance_miles,
        billable_miles=quote.billable_miles,
        rate_per_mile_ksh=quote.rate_per_mile_ksh,
        delivery_fee_ksh=quote.delivery_fee_ksh,
        required_vehicle_category=required_vehicle_category,
        vehicle_id=required_vehicle.id if required_vehicle else None,
        original_delivery_fee_ksh=quote.delivery_fee_ksh,
        proposed_price_ksh=proposed_price,
        minimum_delivery_fee_ksh=quote.minimum_delivery_fee_ksh,
        maximum_delivery_fee_ksh=quote.maximum_delivery_fee_ksh,
        route_duration_seconds=quote.duration_seconds,
        route_polyline=quote.route_polyline,
        parcel_category=category,
        parcel_weight_kg=weight,
        parcel_description=optional_values["parcel_description"],
        is_fragile=is_fragile,
        parcel_photo_url=optional_values["parcel_photo_url"],
        pickup_instructions=optional_values["pickup_instructions"],
        **values,
    )
    db.session.add(trip)
    db.session.flush()

    base_negotiation = Negotiation(
        trip_id=trip.id,
        driver_id=None,
        sender_id=user.id,
        status="awaiting_driver",
        current_offer_cents=proposed_price * 100,
        expires_at=quote.expires_at,
    )
    db.session.add(base_negotiation)
    db.session.flush()
    create_offer(
        base_negotiation,
        offered_by="sender",
        recipient_role="driver",
        amount_ksh=proposed_price,
    )
    base_negotiation.status = "awaiting_driver"
    db.session.add(DeliveryStatusHistory(
        trip_id=trip.id,
        actor_user_id=user.id,
        previous_status=None,
        status="requested",
    ))
    create_notification(
        user.id,
        "parcel.request_submitted",
        "Parcel request received",
        f"Your parcel request {trip.order_reference} is ready for driver offers.",
        resource_type="parcel",
        resource_id=trip.id,
        payload={"order_reference": trip.order_reference},
    )
    notify_eligible_drivers(
        trip,
        "parcel.request_created",
        "New parcel request",
        "A customer submitted a parcel request that may match your vehicle.",
    )
    quote.used_at = datetime.now(timezone.utc)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = Trip.query.filter_by(sender_id=user.id, idempotency_key=idempotency_key).first()
        if existing:
            return success_response(_order_payload(existing), "Delivery request already received")
        used_quote = db.session.get(DeliveryQuote, quote.id)
        if used_quote and used_quote.used_at is not None:
            return error_response("quote_expired", "This route quote has already been used. Recalculate the route.", 409)
        raise
    return success_response(_order_payload(trip), "Delivery request created", 201)


@parcels_bp.get("/customer/orders")
@jwt_required()
def customer_parcel_orders():
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer access required", 403)
    page, per_page = _pagination_args()
    query = Trip.query.filter_by(sender_id=user.id, order_type="parcel").order_by(Trip.created_at.desc())
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    return success_response({
        "items": [trip.to_dict() for trip in pagination.items],
        "page": page,
        "per_page": per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
    })


@parcels_bp.get("/customer/orders/<int:order_id>")
@jwt_required()
def customer_parcel_order(order_id):
    user = _current_customer()
    trip = db.session.get(Trip, order_id)
    if not user:
        return error_response("forbidden", "Customer access required", 403)
    if not trip or trip.sender_id != user.id or trip.order_type != "parcel":
        return error_response("not_found", "Delivery request not found", 404)
    return success_response(_order_payload(trip))


@parcels_bp.get("/customer/track/<string:reference>")
@jwt_required()
def customer_track_parcel(reference):
    user = _current_customer()
    trip = Trip.query.filter_by(order_reference=reference, order_type="parcel").first()
    if not user:
        return error_response("forbidden", "Customer access required", 403)
    if not trip or trip.sender_id != user.id:
        return error_response("not_found", "Delivery request not found", 404)
    return success_response(_order_payload(trip))


@parcels_bp.post("/customer/orders/<int:order_id>/negotiations")
@jwt_required()
def customer_respond_to_offer(order_id):
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer access required", 403)
    trip = Trip.query.filter_by(id=order_id, sender_id=user.id, order_type="parcel").with_for_update().first()
    if not trip:
        return error_response("not_found", "Delivery request not found", 404)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A negotiation action is required", 400)
    action = data.get("action")
    if action not in ("accept", "counteroffer", "reject"):
        return error_response("validation_error", "Invalid negotiation action", 400)
    negotiation_id = data.get("negotiation_id")
    if negotiation_id is not None:
        if isinstance(negotiation_id, bool) or not isinstance(negotiation_id, int):
            return error_response("validation_error", "A valid negotiation must be selected", 400)
        negotiation = Negotiation.query.filter_by(id=negotiation_id, trip_id=trip.id, sender_id=user.id).with_for_update().first()
    else:
        negotiation = _customer_negotiation(trip)
    if not negotiation or not negotiation.driver_id or negotiation.status not in ("open", "agreed"):
        return error_response("not_available", "There is no driver offer to respond to", 409)
    if _negotiation_expired(negotiation):
        db.session.commit()
        return error_response("offer_expired", "This offer has expired", 409)
    offer = negotiation.offers[-1] if negotiation.offers else None
    if (
        not offer
        or offer.status != "pending"
        or offer.recipient_role != "customer"
        or offer.offered_by != "driver"
        or trip.trip_status != "requested"
    ):
        return error_response("not_available", "The current offer is no longer awaiting your response", 409)

    if action == "counteroffer":
        amount = data.get("amount_ksh")
        if not amount_within_delivery_bounds(amount, trip.minimum_delivery_fee_ksh, trip.maximum_delivery_fee_ksh):
            return error_response("price_out_of_range", _price_range_message(trip), 400)
        offer.status = "superseded"
        create_offer(
            negotiation,
            offered_by="sender",
            recipient_role="driver",
            amount_ksh=amount,
            message=_optional_message(data.get("message")),
        )
        if negotiation.driver and negotiation.driver.user:
            _notify(negotiation.driver.user_id, "Customer counteroffer", "The customer sent a counteroffer for your delivery.", "negotiation.counteroffer_received", trip)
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
    return success_response(_order_payload(trip), "Negotiation updated")


@parcels_bp.post("/customer/orders/<int:order_id>/publish")
@jwt_required()
def publish_parcel_quest(order_id):
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer access required", 403)
    trip = Trip.query.filter_by(
        id=order_id,
        sender_id=user.id,
        order_type="parcel",
    ).with_for_update().first()
    if not trip:
        return error_response("not_found", "Delivery request not found", 404)
    if trip.trip_status != "requested" or trip.driver_id is not None or trip.confirmed_at is not None:
        return error_response("already_published", "This delivery can no longer be published", 409)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A quest publication request is required", 400)
    negotiation_id = data.get("negotiation_id")
    if negotiation_id is not None and (isinstance(negotiation_id, bool) or not isinstance(negotiation_id, int)):
        return error_response("validation_error", "Select a valid agreed price", 400)
    if negotiation_id is None:
        negotiation = _customer_negotiation(trip)
    else:
        negotiation = Negotiation.query.filter_by(
            id=negotiation_id,
            trip_id=trip.id,
            sender_id=user.id,
        ).with_for_update().first()
    if (
        not negotiation
        or negotiation.status != "agreed"
        or not negotiation.offers
        or negotiation.offers[-1].status != "accepted"
        or negotiation.current_offer_cents is None
    ):
        return error_response("price_not_agreed", "Agree to a final price before publishing this delivery quest", 409)
    if _negotiation_expired(negotiation):
        db.session.commit()
        return error_response("offer_expired", "The agreed offer has expired. Request a new offer before publishing.", 409)

    now = datetime.now(timezone.utc)
    trip.agreed_delivery_fee_ksh = negotiation.current_offer_cents // 100
    trip.fare_amount_cents = negotiation.current_offer_cents
    trip.quest_published_at = now
    record_trip_status(trip, "available", user.id)
    for competing in Negotiation.query.filter(
        Negotiation.trip_id == trip.id,
        Negotiation.id != negotiation.id,
    ).with_for_update().all():
        if competing.status in ("open", "awaiting_driver"):
            competing.status = "cancelled"
            if competing.offers and competing.offers[-1].status == "pending":
                competing.offers[-1].status = "superseded"
    create_notification(
        user.id,
        "quest.published",
        "Delivery quest published",
        f"Your agreed-price delivery {trip.order_reference} is now available to eligible drivers.",
        resource_type="parcel",
        resource_id=trip.id,
        payload={"order_reference": trip.order_reference},
    )
    notify_eligible_drivers(
        trip,
        "quest.available",
        "New delivery quest",
        "A customer published an agreed-price parcel delivery matching your vehicle.",
    )
    db.session.commit()
    return success_response(_order_payload(trip), "Delivery quest published")


@parcels_bp.post("/customer/orders/<int:order_id>/confirm-driver")
@jwt_required()
def customer_confirm_driver(order_id):
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer access required", 403)
    trip = Trip.query.filter_by(id=order_id, sender_id=user.id, order_type="parcel").first()
    if not trip:
        return error_response("not_found", "Delivery request not found", 404)
    return error_response(
        "delivery_quest_required",
        "Publish the agreed-price delivery quest; the first eligible driver to accept will be assigned.",
        409,
    )


def _current_customer():
    user = db.session.get(User, int(get_jwt_identity()))
    return user if user and user.role == "customer" else None


def _customer_negotiation(trip):
    negotiations = (
        Negotiation.query.filter_by(trip_id=trip.id)
        .order_by(Negotiation.updated_at.desc(), Negotiation.id.desc())
        .all()
    )
    for negotiation in negotiations:
        if negotiation.driver_id and negotiation.status in ("open", "agreed", "assigned"):
            return negotiation
    return negotiations[0] if negotiations else None


def _order_payload(trip):
    negotiation = _customer_negotiation(trip)
    driver = trip.driver
    negotiations = sorted(
        trip.negotiations,
        key=lambda item: (item.updated_at, item.id),
        reverse=True,
    )
    return {
        "order": trip.to_dict(),
        "negotiation": serialize_negotiation(negotiation) if negotiation else _empty_negotiation(trip),
        "negotiations": [serialize_negotiation(item) for item in negotiations],
        "driver": {
            "full_name": driver.full_name,
            "profile_image": driver.profile_image,
            "rating": float(driver.rating) if driver.rating is not None else None,
        } if driver else None,
    }


def _empty_negotiation(trip):
    return {
        "id": None,
        "driver_id": None,
        "driver_name": None,
        "status": None,
        "current_offer": None,
        "current_offer_accepted_by": [],
        "awaiting_role": None,
        "agreed_price_ksh": trip.agreed_delivery_fee_ksh,
        "initial_offer_ksh": trip.proposed_price_ksh,
        "minimum_price_ksh": trip.minimum_delivery_fee_ksh,
        "maximum_price_ksh": trip.maximum_delivery_fee_ksh,
        "history": [],
    }


def _valid_location(location):
    if not isinstance(location, dict):
        return False
    try:
        latitude = float(location["latitude"])
        longitude = float(location["longitude"])
    except (KeyError, TypeError, ValueError):
        return False
    return (
        math.isfinite(latitude)
        and math.isfinite(longitude)
        and -90 <= latitude <= 90
        and -180 <= longitude <= 180
        and isinstance(location.get("address"), str)
        and bool(location["address"].strip())
    )


def _as_utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _price_range_message(trip):
    return f"Offers must be between KSh {trip.minimum_delivery_fee_ksh} and KSh {trip.maximum_delivery_fee_ksh}"


def _optional_message(value):
    if value is None:
        return None
    return value.strip()[:1000] if isinstance(value, str) else None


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


def _negotiation_expired(negotiation):
    if not negotiation.expires_at or _as_utc(negotiation.expires_at) > datetime.now(timezone.utc):
        return False
    negotiation.status = "expired"
    if negotiation.offers and negotiation.offers[-1].status == "pending":
        negotiation.offers[-1].status = "expired"
    return True


def _pagination_args():
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", 20))))
    except ValueError:
        return 1, 20
    return page, per_page
