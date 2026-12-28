import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.models.driver import Driver
from app.models.parcel_negotiation_event import ParcelNegotiationEvent
from app.models.trip import Trip
from app.models.user import User
from app.services.delivery_service import DeliveryRouteError, calculate_delivery_quote, valid_coordinates
from app.services.parcel_negotiation import (
    ParcelNegotiationError,
    negotiation_snapshot,
    parse_offer_amount,
    process_negotiation_action,
)
from app.utils.responses import error_response, paginate, success_response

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


def _validated_route_payload(data):
    coordinates = (
        data.get("pickup_latitude"),
        data.get("pickup_longitude"),
        data.get("destination_latitude"),
        data.get("destination_longitude"),
    )
    if not valid_coordinates(coordinates[0], coordinates[1]) or not valid_coordinates(coordinates[2], coordinates[3]):
        return None
    pickup_address = data.get("pickup_address")
    destination_address = data.get("destination_address")
    if not isinstance(pickup_address, str) or not isinstance(destination_address, str):
        return None
    pickup_address = pickup_address.strip()
    destination_address = destination_address.strip()
    if not pickup_address or len(pickup_address) > 255 or not destination_address or len(destination_address) > 255:
        return None
    pickup = (round(float(coordinates[0]), 7), round(float(coordinates[1]), 7))
    destination = (round(float(coordinates[2]), 7), round(float(coordinates[3]), 7))
    if pickup == destination:
        return None
    return {
        "pickup_address": pickup_address,
        "destination_address": destination_address,
        "pickup_latitude": pickup[0],
        "pickup_longitude": pickup[1],
        "destination_latitude": destination[0],
        "destination_longitude": destination[1],
    }


def _quote_for_customer(user, route_payload, serializer):
    route = calculate_delivery_quote(
        route_payload["pickup_latitude"],
        route_payload["pickup_longitude"],
        route_payload["destination_latitude"],
        route_payload["destination_longitude"],
    )
    signed_data = {"customer_id": user.id, **route_payload, **route}
    return {**route, "quote_token": serializer.dumps(signed_data)}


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
    route_payload = _validated_route_payload(data)
    if not route_payload:
        return error_response("validation_error", "Select two different, valid locations.", 400)
    serializer = _quote_serializer()
    if not serializer:
        return error_response("not_configured", "Secure route quoting is not configured.", 503)
    try:
        quote = _quote_for_customer(user, route_payload, serializer)
    except DeliveryRouteError as error:
        return error_response("route_unavailable", str(error), error.status)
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
            "order": existing.to_dict(),
            "negotiation": negotiation_snapshot(existing),
        }, "Order already placed", 200)

    serializer = _quote_serializer()
    if not serializer:
        return error_response("not_configured", "Secure route quoting is not configured.", 503)
    try:
        quote_data = serializer.loads(data.get("quote_token") or "", max_age=QUOTE_MAX_AGE_SECONDS)
    except SignatureExpired:
        return error_response("quote_expired", "Your route quote expired. Recalculate the route before placing the order.", 409)
    except BadSignature:
        return error_response("invalid_quote", "The route quote is invalid. Recalculate the route before placing the order.", 400)

    route_payload = _validated_route_payload(data)
    expected_route = {key: quote_data.get(key) for key in (
        "pickup_address", "destination_address", "pickup_latitude", "pickup_longitude",
        "destination_latitude", "destination_longitude",
    )}
    if quote_data.get("customer_id") != user.id or route_payload != expected_route:
        return error_response("invalid_quote", "The route quote does not match your selected locations.", 400)

    category = data.get("parcel_category")
    try:
        weight = Decimal(str(data.get("parcel_weight_kg")))
    except (InvalidOperation, TypeError, ValueError):
        weight = Decimal("0")
    if not isinstance(category, str) or category not in PARCEL_CATEGORIES:
        return error_response("validation_error", "Select a valid parcel category.", 400)
    if not weight.is_finite() or weight <= 0:
        return error_response("validation_error", "Enter a parcel weight greater than zero.", 400)
    proposed_price = parse_offer_amount(data.get("proposed_price_ksh", quote_data["delivery_fee_ksh"]))
    if proposed_price is None:
        return error_response("validation_error", "Enter a whole-number offer between KSh 1 and KSh 1,000,000.", 400)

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

    order = Trip(
        driver_id=None,
        customer_id=user.id,
        order_reference=f"ZD-{datetime.now(timezone.utc):%y%m%d}-{uuid.uuid4().hex[:8].upper()}",
        order_type="parcel",
        pickup_location=route_payload["pickup_address"],
        destination=route_payload["destination_address"],
        pickup_latitude=route_payload["pickup_latitude"],
        pickup_longitude=route_payload["pickup_longitude"],
        destination_latitude=route_payload["destination_latitude"],
        destination_longitude=route_payload["destination_longitude"],
        trip_status="pending_negotiation",
        fare_amount_cents=int(quote_data["delivery_fee_ksh"]) * 100,
        route_distance_meters=int(quote_data["distance_meters"]),
        distance_miles=Decimal(quote_data["distance_miles"]),
        rate_per_mile_ksh=Decimal(quote_data["rate_per_mile_ksh"]),
        delivery_fee_ksh=int(quote_data["delivery_fee_ksh"]),
        original_delivery_fee_ksh=int(quote_data["delivery_fee_ksh"]),
        negotiation_status="awaiting_operator",
        parcel_photo_url=parcel_photo_url,
        route_duration_seconds=int(quote_data["duration_seconds"]),
        route_polyline=quote_data["route_polyline"],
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
        db.session.add(ParcelNegotiationEvent(
            trip_id=order.id,
            actor_user_id=user.id,
            actor_role="customer",
            action="offer",
            amount_ksh=proposed_price,
        ))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = Trip.query.filter_by(customer_id=user.id, idempotency_key=idempotency_key).first()
        if existing:
            return success_response({
                "order": existing.to_dict(),
                "negotiation": negotiation_snapshot(existing),
            }, "Order already placed", 200)
        raise
    return success_response({
        "order": order.to_dict(),
        "negotiation": negotiation_snapshot(order),
    }, "Parcel request sent for price review", 201)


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
        "order": order.to_dict(),
        "driver": _public_driver(driver),
        "negotiation": negotiation_snapshot(order),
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
    try:
        updated, negotiation, message = process_negotiation_action(
            order_id, user, "customer", data.get("action"), data.get("amount_ksh")
        )
    except ParcelNegotiationError as error:
        return error_response(error.code, str(error), error.status)
    return success_response({
        "order": updated.to_dict(),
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
        "order": order.to_dict(),
        "driver": _public_driver(driver),
        "negotiation": negotiation_snapshot(order),
    })


def _public_driver(driver):
    if not driver:
        return None
    return {
        "full_name": driver.full_name,
        "profile_image": driver.profile_image,
        "rating": float(driver.rating) if driver.rating is not None else None,
    }
