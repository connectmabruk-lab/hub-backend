import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models.driver import Driver
from app.models.driver_location import DriverLocation
from app.models.parcel_negotiation_event import ParcelNegotiationEvent
from app.models.negotiation import Negotiation
from app.models.trip import DeliveryQuote, DeliveryStatusHistory, Trip
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.delivery_pricing import amount_within_delivery_bounds, negotiation_bounds
from app.services.delivery_service import DeliveryRouteError, calculate_delivery_quote, resolve_google_place
from app.services.negotiation_service import (
    clean_offer_message,
    create_offer,
    negotiation_is_expired,
    price_range_message,
    record_trip_status,
    serialize_negotiation,
)
from app.services.notification_service import create_notification, notify_eligible_drivers
from app.services.parcel_negotiation import (
    ParcelNegotiationError,
    negotiation_snapshot,
    parse_offer_amount,
    process_negotiation_action,
)
from app.utils.responses import error_response, paginate, success_response
from app.services.vehicle_capacity import maximum_vehicle_weight_kg

customer_bp = Blueprint("customer", __name__)
PARCEL_CATEGORIES = {
    "documents", "small_package", "medium_package", "large_package", "electronics",
    "fragile", "clothing", "food", "other",
}
KENYAN_PHONE = re.compile(r"^(?:\+254|0)(?:7|1)\d{8}$")
QUOTE_MAX_AGE_SECONDS = 600


def _current_customer():
    user = db.session.get(User, int(get_jwt_identity()))
    if not user or user.role != "customer" or user.account_status != "active":
        return None
    return user


def _quote_serializer():
    secret_key = current_app.config.get("SECRET_KEY")
    if not secret_key or secret_key == "dev-secret-change-me":
        return None
    return URLSafeTimedSerializer(secret_key, salt="zest-parcel-route-quote")


def _normalise_phone(value):
    return re.sub(r"[\s()-]", "", value) if isinstance(value, str) else ""


def _validated_place_payload(data):
    pickup_place_id = data.get("pickup_place_id")
    destination_place_id = data.get("destination_place_id")
    if not isinstance(pickup_place_id, str) or not isinstance(destination_place_id, str):
        return None
    pickup_place_id = pickup_place_id.strip()
    destination_place_id = destination_place_id.strip()
    if (
        not pickup_place_id
        or len(pickup_place_id) > 512
        or not destination_place_id
        or len(destination_place_id) > 512
        or pickup_place_id == destination_place_id
    ):
        return None
    return {
        "pickup_place_id": pickup_place_id,
        "destination_place_id": destination_place_id,
    }


def _quote_for_customer(user, place_payload, serializer):
    pickup = resolve_google_place(place_payload["pickup_place_id"])
    destination = resolve_google_place(place_payload["destination_place_id"])
    route = calculate_delivery_quote(
        pickup["latitude"],
        pickup["longitude"],
        destination["latitude"],
        destination["longitude"],
    )
    minimum_fee, maximum_fee = negotiation_bounds(route["delivery_fee_ksh"])
    route.setdefault("minimum_delivery_fee_ksh", minimum_fee)
    route.setdefault("maximum_delivery_fee_ksh", maximum_fee)
    signed_data = {
        "nonce": secrets.token_urlsafe(16),
        "customer_id": user.id,
        **place_payload,
        "pickup": pickup,
        "destination": destination,
        **route,
    }
    return {
        **route,
        "pickup": pickup,
        "destination": destination,
        "quote_token": serializer.dumps(signed_data),
    }


@customer_bp.post("/customer/route-quotes")
@jwt_required()
@limiter.limit("30/minute")
def route_quote():
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer account required", 403)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A valid JSON route is required.", 400)
    place_payload = _validated_place_payload(data)
    if not place_payload:
        return error_response("validation_error", "Choose two different locations from Google Places.", 400)
    serializer = _quote_serializer()
    if not serializer:
        return error_response("not_configured", "Secure route quoting is not configured.", 503)
    try:
        quote = _quote_for_customer(user, place_payload, serializer)
    except DeliveryRouteError as error:
        return error_response(error.code, str(error), error.status)
    now = datetime.now(timezone.utc)
    quote_record = DeliveryQuote(
        sender_id=user.id,
        token_hash=hashlib.sha256(quote["quote_token"].encode("utf-8")).hexdigest(),
        pickup_place_id=place_payload["pickup_place_id"],
        destination_place_id=place_payload["destination_place_id"],
        distance_meters=int(quote["distance_meters"]),
        distance_miles=Decimal(str(quote["distance_miles"])),
        billable_miles=int(quote["billable_miles"]),
        rate_per_mile_ksh=Decimal(str(quote["rate_per_mile_ksh"])),
        delivery_fee_ksh=int(quote["delivery_fee_ksh"]),
        minimum_delivery_fee_ksh=int(quote["minimum_delivery_fee_ksh"]),
        maximum_delivery_fee_ksh=int(quote["maximum_delivery_fee_ksh"]),
        duration_seconds=int(quote["duration_seconds"]),
        route_polyline=quote["route_polyline"],
        pickup=quote["pickup"],
        destination=quote["destination"],
        created_at=now,
        expires_at=now + timedelta(seconds=QUOTE_MAX_AGE_SECONDS),
    )
    db.session.add(quote_record)
    db.session.commit()
    return success_response(quote)


@customer_bp.post("/customer/orders")
@jwt_required()
def create_order():
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer account required", 403)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A valid JSON order is required.", 400)
    raw_idempotency_key = data.get("idempotency_key")
    idempotency_key = raw_idempotency_key.strip() if isinstance(raw_idempotency_key, str) else ""
    if len(idempotency_key) < 16 or len(idempotency_key) > 100:
        return error_response("validation_error", "A valid submission key is required.", 400)

    existing = Trip.query.filter_by(customer_id=user.id, idempotency_key=idempotency_key).first()
    if existing:
        return success_response({
            "order": _order_dict(existing),
            "negotiation": _order_negotiation(existing),
            "negotiations": _serialized_negotiations(existing),
        }, "Order already placed", 200)

    serializer = _quote_serializer()
    if not serializer:
        return error_response("not_configured", "Secure route quoting is not configured.", 503)
    quote_token = data.get("quote_token")
    if not isinstance(quote_token, str) or not quote_token:
        return error_response("invalid_quote", "The route quote is invalid. Recalculate the route before placing the order.", 400)
    try:
        quote_data = serializer.loads(quote_token, max_age=QUOTE_MAX_AGE_SECONDS)
    except SignatureExpired:
        return error_response("quote_expired", "Your route quote expired. Recalculate the route before placing the order.", 409)
    except BadSignature:
        return error_response("invalid_quote", "The route quote is invalid. Recalculate the route before placing the order.", 400)

    place_payload = _validated_place_payload(data)
    pickup = quote_data.get("pickup")
    destination = quote_data.get("destination")
    if (
        not place_payload
        or quote_data.get("customer_id") != user.id
        or place_payload != {
            "pickup_place_id": quote_data.get("pickup_place_id"),
            "destination_place_id": quote_data.get("destination_place_id"),
        }
        or not isinstance(pickup, dict)
        or not isinstance(destination, dict)
    ):
        return error_response("invalid_quote", "The route quote does not match your selected locations.", 400)
    quote_record = DeliveryQuote.query.filter_by(
        sender_id=user.id,
        token_hash=hashlib.sha256(quote_token.encode("utf-8")).hexdigest(),
        pickup_place_id=place_payload["pickup_place_id"],
        destination_place_id=place_payload["destination_place_id"],
    ).with_for_update().first()
    if not quote_record:
        return error_response("invalid_quote", "The route quote is invalid or belongs to another customer.", 400)
    try:
        quoted_route_values = {
            "distance_meters": int(quote_data["distance_meters"]),
            "billable_miles": int(quote_data["billable_miles"]),
            "delivery_fee_ksh": int(quote_data["delivery_fee_ksh"]),
        }
    except (KeyError, TypeError, ValueError):
        return error_response("invalid_quote", "Recalculate the route before placing the order.", 400)

    workflow = data.get("negotiation_workflow", "operator")
    if workflow not in ("operator", "marketplace"):
        return error_response("validation_error", "Choose a valid negotiation workflow.", 400)
    marketplace_mode = workflow == "marketplace"

    category = data.get("parcel_category")
    try:
        weight = Decimal(str(data.get("parcel_weight_kg")))
    except (InvalidOperation, TypeError, ValueError):
        weight = Decimal("0")
    if not isinstance(category, str) or category not in PARCEL_CATEGORIES:
        return error_response("validation_error", "Select a valid parcel category.", 400)
    if not weight.is_finite() or weight <= 0 or (marketplace_mode and weight > 1000):
        return error_response("validation_error", "Enter a parcel weight within the supported range.", 400)
    proposed_price = parse_offer_amount(data.get("proposed_price_ksh", quote_data["delivery_fee_ksh"]))
    if proposed_price is None:
        return error_response("validation_error", "Enter a whole-number offer between KSh 1 and KSh 1,000,000.", 400)
    minimum_fee = int(quote_data.get("minimum_delivery_fee_ksh") or quote_record.minimum_delivery_fee_ksh)
    maximum_fee = int(quote_data.get("maximum_delivery_fee_ksh") or quote_record.maximum_delivery_fee_ksh)
    if marketplace_mode and not amount_within_delivery_bounds(proposed_price, minimum_fee, maximum_fee):
        return error_response(
            "price_out_of_range",
            f"Your offer must be between KSh {minimum_fee} and KSh {maximum_fee}.",
            400,
        )
    required_vehicle_category = data.get("required_vehicle_category")
    valid_vehicle_categories = {"bicycle", "motorbike", "van", "truck"}
    if required_vehicle_category is not None and (
        not isinstance(required_vehicle_category, str)
        or required_vehicle_category not in valid_vehicle_categories
    ):
        return error_response("validation_error", "Choose a valid required vehicle category.", 400)
    if marketplace_mode and required_vehicle_category and weight > maximum_vehicle_weight_kg(required_vehicle_category):
        return error_response("vehicle_capacity", "The parcel is too heavy for the selected vehicle category.", 400)
    required_vehicle = Vehicle.query.filter_by(
        vehicle_type=required_vehicle_category, is_active=True, status="active"
    ).first() if required_vehicle_category else None

    sender_name_value = data.get("sender_name") or user.full_name or ""
    recipient_name_value = data.get("recipient_name") or ""
    instructions_value = data.get("delivery_instructions") or ""
    pickup_instructions_value = data.get("pickup_instructions") or ""
    description_value = data.get("parcel_description") or ""
    fragile_value = data.get("is_fragile", False)
    if not all(isinstance(value, str) for value in (
        sender_name_value, recipient_name_value, instructions_value,
        pickup_instructions_value, description_value,
    )) or not isinstance(fragile_value, bool):
        return error_response("validation_error", "Parcel details are invalid.", 400)
    sender_name = sender_name_value.strip()
    sender_phone = _normalise_phone(data.get("sender_phone") or user.phone_number or "")
    recipient_name = recipient_name_value.strip()
    recipient_phone = _normalise_phone(data.get("recipient_phone") or "")
    delivery_instructions = instructions_value.strip()
    if not sender_name or len(sender_name) > 255 or not KENYAN_PHONE.fullmatch(sender_phone):
        return error_response("validation_error", "Enter a sender name and valid Kenyan phone number.", 400)
    if not recipient_name or len(recipient_name) > 255 or not KENYAN_PHONE.fullmatch(recipient_phone):
        return error_response("validation_error", "Enter a recipient name and valid Kenyan phone number.", 400)
    if not delivery_instructions or len(delivery_instructions) > 4000:
        return error_response("validation_error", "Enter delivery instructions (up to 4,000 characters).", 400)
    parcel_photo_url = data.get("parcel_photo_url")
    cloudinary_prefix = (
        f"https://res.cloudinary.com/{current_app.config.get('CLOUDINARY_CLOUD_NAME', '')}/image/upload/"
    )
    if parcel_photo_url is not None and (
        not isinstance(parcel_photo_url, str)
        or len(parcel_photo_url) > 1000
        or not current_app.config.get("CLOUDINARY_CLOUD_NAME")
        or not parcel_photo_url.startswith(cloudinary_prefix)
    ):
        return error_response("validation_error", "The parcel photo upload is invalid.", 400)

    try:
        current_route = calculate_delivery_quote(
            pickup["latitude"],
            pickup["longitude"],
            destination["latitude"],
            destination["longitude"],
        )
    except DeliveryRouteError as error:
        return error_response(error.code, str(error), error.status)
    if any(int(current_route[field]) != quoted_route_values[field] for field in quoted_route_values):
        return error_response(
            "route_changed",
            "The route or delivery price changed. Recalculate the route before placing the order.",
            409,
        )

    now = datetime.now(timezone.utc)
    if (
        quote_record.used_at is not None
        or (quote_record.expires_at.replace(tzinfo=timezone.utc) if quote_record.expires_at.tzinfo is None else quote_record.expires_at)
        <= now
    ):
        return error_response("quote_expired", "This route quote has already been used or expired. Recalculate the route.", 409)

    order = Trip(
        driver_id=None,
        customer_id=user.id,
        order_reference=f"ZD-{datetime.now(timezone.utc):%y%m%d}-{uuid.uuid4().hex[:8].upper()}",
        order_type="parcel",
        pickup_location=pickup["address"],
        destination=destination["address"],
        pickup_latitude=pickup["latitude"],
        pickup_longitude=pickup["longitude"],
        pickup_place_id=pickup["place_id"],
        destination_latitude=destination["latitude"],
        destination_longitude=destination["longitude"],
        destination_place_id=destination["place_id"],
        delivery_quote_id=quote_record.id,
        trip_status="requested" if workflow == "marketplace" else "pending_negotiation",
        fare_amount_cents=int(current_route["delivery_fee_ksh"]) * 100,
        route_distance_meters=int(current_route["distance_meters"]),
        distance_miles=Decimal(current_route["distance_miles"]),
        billable_miles=int(current_route["billable_miles"]),
        rate_per_mile_ksh=Decimal(current_route["rate_per_mile_ksh"]),
        delivery_fee_ksh=int(current_route["delivery_fee_ksh"]),
        required_vehicle_category=required_vehicle_category,
        vehicle_id=required_vehicle.id if required_vehicle else None,
        original_delivery_fee_ksh=int(current_route["delivery_fee_ksh"]),
        proposed_price_ksh=proposed_price,
        minimum_delivery_fee_ksh=minimum_fee,
        maximum_delivery_fee_ksh=maximum_fee,
        negotiation_status="awaiting_driver" if workflow == "marketplace" else "awaiting_operator",
        parcel_photo_url=parcel_photo_url,
        route_duration_seconds=int(current_route["duration_seconds"]),
        route_polyline=current_route["route_polyline"],
        parcel_category=category,
        parcel_weight_kg=weight,
        parcel_description=description_value.strip()[:4000] or None,
        is_fragile=fragile_value or category == "fragile",
        sender_name=sender_name,
        sender_phone=sender_phone,
        recipient_name=recipient_name,
        recipient_phone=recipient_phone,
        pickup_instructions=pickup_instructions_value.strip()[:4000] or None,
        delivery_instructions=delivery_instructions,
        idempotency_key=idempotency_key,
    )
    db.session.add(order)
    try:
        db.session.flush()
        if workflow == "marketplace":
            negotiation = Negotiation(
                trip_id=order.id,
                driver_id=None,
                sender_id=user.id,
                status="awaiting_driver",
                current_offer_cents=proposed_price * 100,
                expires_at=now + timedelta(hours=24),
            )
            db.session.add(negotiation)
            db.session.flush()
            create_offer(
                negotiation,
                offered_by="sender",
                recipient_role="driver",
                amount_ksh=proposed_price,
            )
            negotiation.status = "awaiting_driver"
            db.session.add(DeliveryStatusHistory(
                trip_id=order.id,
                actor_user_id=user.id,
                previous_status=None,
                status="requested",
            ))
            create_notification(
                user.id,
                "parcel.request_submitted",
                "Parcel request received",
                f"Your parcel request {order.order_reference} is ready for driver offers.",
                resource_type="parcel",
                resource_id=order.id,
                payload={"order_reference": order.order_reference},
            )
            notify_eligible_drivers(
                order,
                "parcel.request_created",
                "New parcel request",
                "A customer submitted a parcel request that may match your vehicle.",
            )
        else:
            db.session.add(ParcelNegotiationEvent(
                trip_id=order.id,
                actor_user_id=user.id,
                actor_role="customer",
                action="offer",
                amount_ksh=proposed_price,
            ))
        quote_record.used_at = now
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = Trip.query.filter_by(customer_id=user.id, idempotency_key=idempotency_key).first()
        if existing:
            return success_response({
                "order": _order_dict(existing),
                "negotiation": _order_negotiation(existing),
                "negotiations": _serialized_negotiations(existing),
            }, "Order already placed", 200)
        raise
    return success_response({
        "order": _order_dict(order),
        "negotiation": _order_negotiation(order),
        "negotiations": _serialized_negotiations(order),
    }, "Parcel request created", 201)


@customer_bp.get("/customer/orders")
@jwt_required()
def list_orders():
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer account required", 403)
    query = Trip.query.filter_by(customer_id=user.id, order_type="parcel").order_by(Trip.created_at.desc())
    return success_response(paginate(query, request.args.get("page", 1), request.args.get("per_page", 20)))


@customer_bp.get("/customer/orders/<int:order_id>")
@jwt_required()
def get_order(order_id):
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer account required", 403)
    order = Trip.query.filter_by(id=order_id, customer_id=user.id, order_type="parcel").first()
    if not order:
        return error_response("not_found", "Order not found", 404)
    driver = db.session.get(Driver, order.driver_id) if order.driver_id else None
    return success_response({
        "order": _order_dict(order),
        "driver": _public_driver(driver),
        "driver_location": _active_driver_location(order),
        "negotiation": _order_negotiation(order),
        "negotiations": _serialized_negotiations(order),
    })


@customer_bp.post("/customer/orders/<int:order_id>/negotiations")
@jwt_required()
@limiter.limit("30/minute")
def update_order_negotiation(order_id):
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer account required", 403)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A valid negotiation action is required.", 400)
    order = Trip.query.filter_by(
        id=order_id,
        customer_id=user.id,
        order_type="parcel",
    ).first()
    if order and order.negotiations:
        try:
            updated, negotiation = _respond_to_marketplace_offer(order, user, data)
        except ParcelNegotiationError as error:
            return error_response(error.code, str(error), error.status)
        return success_response({
            "order": _order_dict(updated),
            "negotiation": serialize_negotiation(negotiation),
            "negotiations": _serialized_negotiations(updated),
        }, "Negotiation updated")
    try:
        updated, negotiation, message = process_negotiation_action(
            order_id, user, "customer", data.get("action"), data.get("amount_ksh")
        )
    except ParcelNegotiationError as error:
        return error_response(error.code, str(error), error.status)
    return success_response({
        "order": _order_dict(updated),
        "negotiation": negotiation,
    }, message)


@customer_bp.get("/customer/track/<string:order_reference>")
@jwt_required()
def track_order(order_reference):
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer account required", 403)
    order = Trip.query.filter_by(
        customer_id=user.id,
        order_reference=order_reference,
        order_type="parcel",
    ).first()
    if not order:
        return error_response("not_found", "Delivery not found", 404)
    driver = db.session.get(Driver, order.driver_id) if order.driver_id else None
    return success_response({
        "order": _order_dict(order),
        "driver": _public_driver(driver),
        "driver_location": _active_driver_location(order),
        "negotiation": _order_negotiation(order),
        "negotiations": _serialized_negotiations(order),
    })


@customer_bp.post("/customer/orders/<int:order_id>/publish")
@jwt_required()
def publish_parcel_quest(order_id):
    user = _current_customer()
    if not user:
        return error_response("forbidden", "Customer account required", 403)
    order = Trip.query.filter_by(
        id=order_id,
        customer_id=user.id,
        order_type="parcel",
    ).with_for_update().first()
    if not order:
        return error_response("not_found", "Delivery request not found", 404)
    if order.trip_status != "requested" or order.driver_id is not None or order.confirmed_at is not None:
        return error_response("already_published", "This delivery can no longer be published.", 409)
    data = request.get_json(silent=True)
    negotiation_id = data.get("negotiation_id") if isinstance(data, dict) else None
    if negotiation_id is not None and (isinstance(negotiation_id, bool) or not isinstance(negotiation_id, int)):
        return error_response("validation_error", "Select a valid agreed price.", 400)
    if negotiation_id is None:
        return error_response("validation_error", "Select an agreed driver offer before publishing.", 400)
    negotiation = Negotiation.query.filter_by(
        id=negotiation_id,
        trip_id=order.id,
        sender_id=user.id,
    ).with_for_update().first()
    if (
        not negotiation
        or negotiation.status != "agreed"
        or not negotiation.offers
        or negotiation.offers[-1].status != "accepted"
        or negotiation.current_offer_cents is None
    ):
        return error_response("price_not_agreed", "Agree to a final price before publishing this delivery quest.", 409)
    if negotiation_is_expired(negotiation):
        db.session.commit()
        return error_response("offer_expired", "The agreed offer has expired. Request a new offer before publishing.", 409)

    now = datetime.now(timezone.utc)
    order.agreed_delivery_fee_ksh = negotiation.current_offer_cents // 100
    order.negotiation_status = "agreed"
    order.fare_amount_cents = negotiation.current_offer_cents
    order.quest_published_at = now
    record_trip_status(order, "available", user.id)
    for competing in Negotiation.query.filter(
        Negotiation.trip_id == order.id,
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
        f"Your agreed-price delivery {order.order_reference} is now available to eligible drivers.",
        resource_type="parcel",
        resource_id=order.id,
        payload={"order_reference": order.order_reference},
    )
    notify_eligible_drivers(
        order,
        "quest.available",
        "New delivery quest",
        "A customer published an agreed-price parcel delivery matching your vehicle.",
    )
    db.session.commit()
    return success_response({
        "order": _order_dict(order),
        "negotiation": serialize_negotiation(negotiation),
        "negotiations": _serialized_negotiations(order),
    }, "Delivery quest published")


def _respond_to_marketplace_offer(order, user, data):
    action = data.get("action")
    if action not in ("accept", "counteroffer", "reject"):
        raise ParcelNegotiationError("validation_error", "Invalid negotiation action.", 400)
    negotiation_id = data.get("negotiation_id")
    if negotiation_id is None:
        raise ParcelNegotiationError("validation_error", "Select a driver offer to respond to.", 400)
    if isinstance(negotiation_id, bool) or not isinstance(negotiation_id, int):
        raise ParcelNegotiationError("validation_error", "A valid negotiation must be selected.", 400)
    negotiation = Negotiation.query.filter_by(
        id=negotiation_id,
        trip_id=order.id,
        sender_id=user.id,
    ).with_for_update().first()
    if not negotiation or not negotiation.driver_id or negotiation.status not in ("open", "agreed"):
        raise ParcelNegotiationError("not_available", "There is no driver offer to respond to.", 409)
    if order.trip_status != "requested" or order.driver_id is not None:
        raise ParcelNegotiationError("not_available", "This delivery is no longer open for negotiation.", 409)
    if negotiation_is_expired(negotiation):
        db.session.commit()
        raise ParcelNegotiationError("offer_expired", "This offer has expired.", 409)
    offer = negotiation.offers[-1] if negotiation.offers else None
    if not offer or offer.status != "pending" or offer.recipient_role != "customer" or offer.offered_by != "driver":
        raise ParcelNegotiationError("not_available", "The current offer is no longer awaiting your response.", 409)

    if action == "counteroffer":
        amount = data.get("amount_ksh")
        if not amount_within_delivery_bounds(amount, order.minimum_delivery_fee_ksh, order.maximum_delivery_fee_ksh):
            raise ParcelNegotiationError("price_out_of_range", price_range_message(order), 400)
        offer.status = "superseded"
        create_offer(
            negotiation,
            offered_by="sender",
            recipient_role="driver",
            amount_ksh=amount,
            message=clean_offer_message(data.get("message")),
        )
        _notify_marketplace(
            negotiation.driver.user_id,
            "Customer counteroffer",
            "The customer sent a counteroffer for your delivery.",
            "negotiation.counteroffer_received",
            order,
        )
    elif action == "reject":
        offer.status = "declined"
        offer.responded_by_role = "sender"
        negotiation.status = "rejected"
        _notify_marketplace(
            negotiation.driver.user_id,
            "Offer declined",
            "The customer declined your delivery offer.",
            "negotiation.offer_declined",
            order,
        )
    else:
        offer.status = "accepted"
        offer.responded_by_role = "sender"
        negotiation.status = "agreed"
        order.negotiation_status = "agreed"
        order.agreed_delivery_fee_ksh = offer.amount_cents // 100
        order.fare_amount_cents = offer.amount_cents
        _notify_marketplace(
            negotiation.driver.user_id,
            "Offer accepted",
            "The customer accepted your price. They can now publish the delivery quest.",
            "negotiation.price_agreed",
            order,
        )
    db.session.commit()
    return order, negotiation


def _order_negotiation(order):
    if order.negotiations:
        ordered = sorted(order.negotiations, key=lambda item: (item.updated_at, item.id), reverse=True)
        selected = next(
            (
                item for item in ordered
                if item.driver_id is not None and item.status in ("open", "agreed", "assigned")
            ),
            ordered[0],
        )
        return serialize_negotiation(selected)
    return negotiation_snapshot(order)


def _serialized_negotiations(order):
    return [
        serialize_negotiation(item)
        for item in sorted(order.negotiations, key=lambda item: (item.updated_at, item.id), reverse=True)
    ]


def _order_dict(order):
    result = order.to_dict()
    if order.negotiations:
        result["negotiations"] = _serialized_negotiations(order)
    return result


def _notify_marketplace(user_id, title, message, event_type, order):
    create_notification(
        user_id,
        event_type,
        title,
        message,
        resource_type="parcel",
        resource_id=order.id,
        payload={"order_reference": order.order_reference},
    )


def _public_driver(driver):
    if not driver:
        return None
    return {
        "full_name": driver.full_name,
        "profile_image": driver.profile_image,
        "rating": float(driver.rating) if driver.rating is not None else None,
    }


def _active_driver_location(order):
    active_statuses = {
        "driver_assigned", "pickup_in_progress", "accepted", "arrived",
        "picked_up", "in_transit", "in_progress",
    }
    if order.trip_status not in active_statuses or not order.driver_id:
        return None
    location = DriverLocation.query.filter_by(
        driver_id=order.driver_id,
        trip_id=order.id,
    ).first()
    return location.to_dict() if location else None
