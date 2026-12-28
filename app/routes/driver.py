from flask import Blueprint, request, jsonify, g
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.driver import Driver
from app.models.trip import Trip
from app.models.earnings import Earnings
from app.models.quest import Quest
from app.models.driver_quest import DriverQuest
from app.models.notification import Notification
from app.utils.responses import success_response, error_response, paginate
from app.security.decorators import require_driver
from app.services.audit_service import log_audit
from app.utils.validators import validate_phone
from datetime import datetime, timezone
from sqlalchemy import or_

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
