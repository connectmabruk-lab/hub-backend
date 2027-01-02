from flask import Blueprint, current_app, request, jsonify, g
from flask_jwt_extended import jwt_required, get_jwt_identity
import os
from app.extensions import db
from app.models.user import User
from app.models.driver import Driver
from app.models.trip import Trip
from app.models.earnings import Earnings
from app.models.quest import Quest
from app.models.driver_quest import DriverQuest
from app.models.notification import Notification
from app.models.vehicle import Vehicle
from app.utils.responses import success_response, error_response, paginate
from app.security.decorators import require_driver
from app.services.audit_service import log_audit
from app.utils.validators import validate_phone
from datetime import datetime, timezone
from sqlalchemy import or_
from app.services.vehicle_capacity import normalize_vehicle_category

driver_bp = Blueprint("driver", __name__)


def _current_driver():
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    return user, user.driver if user else None


@driver_bp.get("/driver/profile")
@jwt_required()
def profile():
    user, driver = _current_driver()
    if not user:
        return error_response("not_found", "User not found", 404)
    return success_response({"user": user.to_dict(), "driver": driver.to_dict() if driver else None})


@driver_bp.patch("/driver/profile")
@jwt_required()
def update_profile():
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    data = request.get_json(silent=True) or {}
    if "full_name" in data:
        driver.full_name = data["full_name"].strip()
    if "phone_number" in data:
        phone = data["phone_number"].strip() or None
        if phone and not validate_phone(phone):
            return error_response("validation_error", "Invalid phone number", 400)
        driver.phone_number = phone
    driver.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    return success_response({"driver": driver.to_dict()}, "Profile updated")


@driver_bp.get("/driver/dashboard")
@jwt_required()
def dashboard():
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    total_earnings = db.session.query(db.func.coalesce(db.func.sum(Earnings.net_amount_cents), 0)).filter(
        Earnings.driver_id == driver.id
    ).scalar() or 0
    total_trips = Trip.query.filter_by(driver_id=driver.id).count()
    completed_trips = Trip.query.filter_by(driver_id=driver.id, trip_status="completed").count()
    active_quests = DriverQuest.query.filter_by(driver_id=driver.id, completion_status="active").count()
    completed_quests = DriverQuest.query.filter_by(driver_id=driver.id, completion_status="completed").count()
    notifications = Notification.query.filter_by(user_id=user.id).order_by(
        Notification.created_at.desc()
    ).limit(20).all()
    return success_response({
        "driver": driver.to_dict(),
        "summary": {
            "total_earnings_cents": int(total_earnings),
            "total_trips": total_trips,
            "completed_trips": completed_trips,
            "active_quests": active_quests,
            "completed_quests": completed_quests,
        },
        "notifications": [n.to_dict() for n in notifications],
    })


@driver_bp.patch("/driver/availability")
@jwt_required()
def availability():
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    data = request.get_json(silent=True) or {}
    status = data.get("availability_status")
    if status not in ("online", "offline", "busy"):
        return error_response("validation_error", "Invalid availability status", 400)
    driver.availability_status = status
    driver.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    return success_response({"driver": driver.to_dict()}, "Availability updated")


@driver_bp.get("/driver/notifications")
@jwt_required()
def notifications_list():
    user, _ = _current_driver()
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    query = Notification.query.filter_by(user_id=user.id).order_by(Notification.created_at.desc())
    return success_response(paginate(query, page, per_page))


@driver_bp.post("/driver/notifications/<int:notification_id>/read")
@jwt_required()
def mark_read(notification_id):
    user, _ = _current_driver()
    n = db.session.get(Notification, notification_id)
    if not n or n.user_id != user.id:
        return error_response("not_found", "Notification not found", 404)
    if not n.read_at:
        n.read_at = datetime.now(timezone.utc)
        db.session.commit()
    return success_response({"notification": n.to_dict()}, "Marked as read")


@driver_bp.get("/driver/quests")
@jwt_required()
def quests():
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    quests = Quest.query.filter(
        Quest.publication_status == "published",
        Quest.start_date <= now,
        or_(Quest.end_date.is_(None), Quest.end_date >= now),
    ).all()
    driver_quests = {dq.quest_id: dq.to_dict() for dq in DriverQuest.query.filter_by(driver_id=driver.id).all()}
    result = []
    for q in quests:
        item = q.to_dict()
        item["my_progress"] = driver_quests.get(q.id, {}).get("progress", 0)
        item["my_status"] = driver_quests.get(q.id, {}).get("completion_status", "not_joined")
        result.append(item)
    return success_response(result)


@driver_bp.post("/driver/registration")
@jwt_required()
@require_driver
def submit_registration():
    user = g.current_user
    driver = user.driver
    if user.role != "driver" or not driver:
        return error_response("forbidden", "Driver access required", 403)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A valid JSON registration is required", 400)

    full_name = data.get("full_name")
    phone = data.get("phone_number")
    vehicle_plate = data.get("vehicle_plate")
    if not isinstance(full_name, str) or len(full_name.strip()) < 2 or len(full_name.strip()) > 255:
        return error_response("validation_error", "A valid full legal name is required", 400)
    if not isinstance(phone, str) or not phone.strip() or not validate_phone(phone.strip()):
        return error_response("validation_error", "Invalid phone number", 400)
    age_value = data.get("age")
    if isinstance(age_value, bool):
        return error_response("validation_error", "Age must be a valid number", 400)
    try:
        age = int(age_value)
    except (TypeError, ValueError):
        return error_response("validation_error", "Age must be a valid number", 400)
    if isinstance(age_value, float) and not age_value.is_integer():
        return error_response("validation_error", "Age must be a whole number", 400)
    if age < 18:
        return error_response("validation_error", "Applicant must be at least 18 years old", 400)
    if not isinstance(vehicle_plate, str) or not vehicle_plate.strip() or len(vehicle_plate.strip()) > 50:
        return error_response("validation_error", "Vehicle number plate is required", 400)
    if data.get("consent") is not True:
        return error_response("validation_error", "Consent and accuracy confirmation are required", 400)

    document_fields = {
        "passport_photo": "passport_photo_path",
        "licence_front": "licence_front_path",
        "vehicle_photo": "vehicle_photo_path",
    }
    document_root = os.path.realpath(
        os.path.join(current_app.instance_path, "private_documents", str(user.id))
    )
    for field in document_fields.values():
        path = getattr(driver, field)
        if not path or os.path.commonpath((document_root, os.path.realpath(path))) != document_root or not os.path.isfile(path):
            return error_response(
                "validation_error",
                "Upload a passport photo, licence front, and vehicle photo before submitting",
                400,
            )

    vehicle_category = normalize_vehicle_category(data.get("vehicle_category"))
    if vehicle_category is None:
        return error_response("validation_error", "Choose bicycle, motorbike, van, or truck", 400)
    if Vehicle.query.filter_by(vehicle_type=vehicle_category, is_active=True, status="active").first() is None:
        from app.services.vehicle_catalog import seed_vehicle_catalog
        seed_vehicle_catalog()
    vehicle = None
    if data.get("vehicle_id") is not None:
        try:
            vehicle_id = int(data["vehicle_id"])
        except (TypeError, ValueError):
            return error_response("validation_error", "Invalid vehicle selection", 400)
        vehicle = db.session.get(Vehicle, vehicle_id)
        if not vehicle or not vehicle.is_active or vehicle.vehicle_type != vehicle_category:
            return error_response("validation_error", "Select an active vehicle matching the chosen category", 400)
    else:
        vehicle = Vehicle.query.filter_by(
            vehicle_type=vehicle_category, is_active=True, status="active"
        ).first()
        if not vehicle:
            return error_response("vehicle_catalog_unavailable", "The selected vehicle category is not registered. Please try again.", 409)

    driver.full_name = full_name.strip()
    driver.phone_number = phone.strip()
    driver.age = age
    driver.vehicle_plate = vehicle_plate.strip().upper()
    driver.vehicle_category = vehicle_category
    driver.vehicle_id = vehicle.id
    driver.verification_status = "pending_verification"
    now = datetime.now(timezone.utc)
    driver.verification_submitted_at = now
    driver.verification_reviewed_at = None
    driver.verification_reviewed_by = None
    driver.verification_rejection_reason = None
    driver.updated_at = now
    db.session.commit()
    log_audit(user, "driver_registration_submitted", "driver", driver.id, {
        "vehicle_plate": driver.vehicle_plate,
    })
    return success_response(
        {"driver": driver.to_dict()},
        "Registration submitted for verification",
        201,
    )


@driver_bp.get("/driver/verification")
@jwt_required()
@require_driver
def verification_status():
    user = g.current_user
    if user.role != "driver" or not user.driver:
        return error_response("forbidden", "Driver access required", 403)
    driver = user.driver
    return success_response({
        "verification_status": driver.verification_status,
        "submitted": driver.verification_status not in ("incomplete",),
        "can_accept_orders": driver.verification_status == "approved",
        "verification_submitted_at": driver.verification_submitted_at.isoformat() if driver.verification_submitted_at else None,
        "verification_reviewed_at": driver.verification_reviewed_at.isoformat() if driver.verification_reviewed_at else None,
        "verification_rejection_reason": driver.verification_rejection_reason,
    })
