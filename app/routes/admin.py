from flask import Blueprint, request, jsonify, g
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.driver import Driver
from app.models.trip import Trip
from app.models.earnings import Earnings
from app.models.quest import Quest
from app.models.announcement import Announcement
from app.models.app_settings import AppSettings
from app.models.audit_log import AuditLog
from app.services.parcel_negotiation import (
    ParcelNegotiationError,
    negotiation_snapshot,
    process_negotiation_action,
)
from app.security.decorators import require_admin, require_permission
from app.utils.responses import success_response, error_response, paginate
from app.services.audit_service import log_audit
from datetime import datetime, timezone
from sqlalchemy import func

admin_bp = Blueprint("admin", __name__)


def _current_user():
    return db.session.get(User, int(get_jwt_identity()))


def _require_role(role):
    user = _current_user()
    if not user or user.role != role:
        return error_response("forbidden", f"Role '{role}' required"), 403
    return None


# ---------- Overview ----------
@admin_bp.get("/admin/overview")
@jwt_required()
@require_admin
def overview():
    user = _current_user()
    total_drivers = Driver.query.count()
    approved = Driver.query.filter_by(verification_status="approved").count()
    pending = Driver.query.filter(
        Driver.verification_status.in_(("pending", "pending_verification"))
    ).count()
    suspended = Driver.query.filter_by(verification_status="suspended").count()
    active_drivers = Driver.query.filter_by(availability_status="online").count()
    total_trips = Trip.query.count()
    completed_trips = Trip.query.filter_by(trip_status="completed").count()
    cancelled_trips = Trip.query.filter_by(trip_status="cancelled").count()
    total_earnings = db.session.query(func.coalesce(func.sum(Earnings.net_amount_cents), 0)).scalar() or 0
    total_quests = Quest.query.count()
    published_quests = Quest.query.filter_by(publication_status="published").count()
    return success_response({
        "total_drivers": total_drivers,
        "approved_drivers": approved,
        "pending_verification": pending,
        "suspended_drivers": suspended,
        "active_drivers": active_drivers,
        "total_trips": total_trips,
        "completed_trips": completed_trips,
        "cancelled_trips": cancelled_trips,
        "total_driver_earnings_cents": int(total_earnings),
        "total_quests": total_quests,
        "published_quests": published_quests,
    })


# ---------- Drivers ----------
@admin_bp.get("/admin/drivers")
@jwt_required()
@require_admin
def list_drivers():
    query = Driver.query.join(User).order_by(Driver.created_at.desc())
    status = request.args.get("status")
    if status:
        query = query.filter(Driver.verification_status == status)
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))


@admin_bp.get("/admin/drivers/<int:driver_id>")
@jwt_required()
@require_admin
def get_driver(driver_id):
    driver = db.session.get(Driver, driver_id)
    if not driver:
        return error_response("not_found", "Driver not found", 404)
    return success_response({"driver": driver.to_dict()})


@admin_bp.patch("/admin/drivers/<int:driver_id>")
@jwt_required()
@require_admin
@require_permission("drivers:write")
def update_driver(driver_id):
    user = _current_user()
    driver = db.session.get(Driver, driver_id)
    if not driver:
        return error_response("not_found", "Driver not found", 404)
    data = request.get_json(silent=True) or {}
    for field in ("full_name", "phone_number", "profile_image", "availability_status"):
        if field in data:
            setattr(driver, field, data[field])
    if "verification_status" in data:
        driver.verification_status = data["verification_status"]
        if data["verification_status"] in ("approved", "rejected"):
            driver.verification_reviewed_at = datetime.now(timezone.utc)
            driver.verification_reviewed_by = user.id
            if data["verification_status"] == "approved":
                driver.verification_rejection_reason = None
        else:
            driver.verification_reviewed_at = None
            driver.verification_reviewed_by = None
            driver.verification_rejection_reason = None
    driver.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    log_audit(user, "driver_update", "driver", driver.id, data)
    return success_response({"driver": driver.to_dict()}, "Driver updated")


@admin_bp.post("/admin/drivers/<int:driver_id>/approve")
@jwt_required()
@require_admin
@require_permission("drivers:approve")
def approve_driver(driver_id):
    user = _current_user()
    driver = db.session.get(Driver, driver_id)
    if not driver:
        return error_response("not_found", "Driver not found", 404)
    driver.verification_status = "approved"
    driver.verification_reviewed_at = datetime.now(timezone.utc)
    driver.verification_reviewed_by = user.id
    driver.verification_rejection_reason = None
    driver.user.account_status = "active"
    driver.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    log_audit(user, "driver_approve", "driver", driver.id, {})
    return success_response({"driver": driver.to_dict()}, "Driver approved")


@admin_bp.post("/admin/drivers/<int:driver_id>/reject")
@jwt_required()
@require_admin
@require_permission("drivers:approve")
def reject_driver(driver_id):
    user = _current_user()
    driver = db.session.get(Driver, driver_id)
    if not driver:
        return error_response("not_found", "Driver not found", 404)
    data = request.get_json(silent=True) or {}
    reason = data.get("reason")
    if reason is not None and (not isinstance(reason, str) or len(reason.strip()) > 1000):
        return error_response("validation_error", "The rejection reason must be under 1,000 characters.", 400)
    driver.verification_status = "rejected"
    driver.verification_reviewed_at = datetime.now(timezone.utc)
    driver.verification_reviewed_by = user.id
    driver.verification_rejection_reason = reason.strip() or None if isinstance(reason, str) else None
    driver.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    log_audit(user, "driver_reject", "driver", driver.id, {})
    return success_response({"driver": driver.to_dict()}, "Driver rejected")


@admin_bp.post("/admin/drivers/<int:driver_id>/suspend")
@jwt_required()
@require_admin
@require_permission("drivers:suspend")
def suspend_driver(driver_id):
    user = _current_user()
    driver = db.session.get(Driver, driver_id)
    if not driver:
        return error_response("not_found", "Driver not found", 404)
    driver.verification_status = "suspended"
    driver.user.account_status = "suspended"
    driver.availability_status = "offline"
    driver.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    log_audit(user, "driver_suspend", "driver", driver.id, {})
    return success_response({"driver": driver.to_dict()}, "Driver suspended")


# ---------- Trips ----------
@admin_bp.get("/admin/trips")
@jwt_required()
@require_admin
def admin_trips():
    query = Trip.query.order_by(Trip.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))


@admin_bp.get("/admin/parcels")
@require_permission("trips:read")
def admin_parcels():
    query = Trip.query.filter_by(order_type="parcel").order_by(Trip.created_at.desc())
    raw_page = request.args.get("page")
    raw_per_page = request.args.get("per_page")
    page = 1 if raw_page is None else request.args.get("page", type=int)
    per_page = 20 if raw_per_page is None else request.args.get("per_page", type=int)
    if page is None or per_page is None:
        return error_response("validation_error", "Page values must be whole numbers.", 400)
    page = max(1, page)
    per_page = min(100, max(1, per_page))
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    return success_response({
        "items": [{
            "order": trip.to_dict(),
            "negotiation": negotiation_snapshot(trip),
            "customer": trip.customer.to_dict() if trip.customer else None,
            "driver": trip.driver.to_dict() if trip.driver else None,
        } for trip in pagination.items],
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
    })


@admin_bp.post("/admin/parcels/<int:trip_id>/negotiations")
@require_permission("trips:write")
def update_parcel_negotiation(trip_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A valid negotiation action is required.", 400)
    user = g.current_user
    try:
        trip, negotiation, message = process_negotiation_action(
            trip_id, user, "operator", data.get("action"), data.get("amount_ksh")
        )
    except ParcelNegotiationError as error:
        return error_response(error.code, str(error), error.status)
    log_audit(
        user,
        f"parcel_negotiation_{data['action']}",
        "trip",
        trip.id,
        {"amount_ksh": data.get("amount_ksh")},
    )
    return success_response({
        "order": trip.to_dict(),
        "negotiation": negotiation,
    }, message)


# ---------- Earnings ----------
@admin_bp.get("/admin/earnings")
@jwt_required()
@require_admin
def admin_earnings():
    query = Earnings.query.order_by(Earnings.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))


# ---------- Quests ----------
@admin_bp.get("/admin/quests")
@jwt_required()
@require_admin
def admin_quests():
    query = Quest.query.order_by(Quest.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))


@admin_bp.post("/admin/quests")
@jwt_required()
@require_admin
@require_permission("quests:write")
def create_quest():
    user = _current_user()
    data = request.get_json(silent=True) or {}
    for field in ("title", "reward_amount_cents"):
        if field not in data:
            return error_response("validation_error", f"Missing {field}", 400)
    quest = Quest(
        title=data["title"],
        description=data.get("description"),
        reward_amount_cents=int(data["reward_amount_cents"]),
        requirements=data.get("requirements"),
        publication_status=data.get("publication_status", "draft"),
    )
    if data.get("start_date"):
        quest.start_date = datetime.fromisoformat(data["start_date"])
    if data.get("end_date"):
        quest.end_date = datetime.fromisoformat(data["end_date"])
    db.session.add(quest)
    db.session.commit()
    log_audit(user, "quest_create", "quest", quest.id, data)
    return success_response({"quest": quest.to_dict()}, "Quest created", 201)


@admin_bp.patch("/admin/quests/<int:quest_id>")
@jwt_required()
@require_admin
@require_permission("quests:write")
def update_quest(quest_id):
    user = _current_user()
    quest = db.session.get(Quest, quest_id)
    if not quest:
        return error_response("not_found", "Quest not found", 404)
    data = request.get_json(silent=True) or {}
    for field in ("title", "description", "requirements", "publication_status"):
        if field in data:
            setattr(quest, field, data[field])
    if "reward_amount_cents" in data:
        quest.reward_amount_cents = int(data["reward_amount_cents"])
    if "start_date" in data and data["start_date"]:
        quest.start_date = datetime.fromisoformat(data["start_date"])
    if "end_date" in data and data["end_date"]:
        quest.end_date = datetime.fromisoformat(data["end_date"])
    quest.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    log_audit(user, "quest_update", "quest", quest.id, data)
    return success_response({"quest": quest.to_dict()}, "Quest updated")


@admin_bp.delete("/admin/quests/<int:quest_id>")
@jwt_required()
@require_admin
@require_permission("quests:write")
def delete_quest(quest_id):
    user = _current_user()
    quest = db.session.get(Quest, quest_id)
    if not quest:
        return error_response("not_found", "Quest not found", 404)
    db.session.delete(quest)
    db.session.commit()
    log_audit(user, "quest_delete", "quest", quest_id, {})
    return success_response(None, "Quest deleted")


# ---------- Announcements ----------
@admin_bp.get("/admin/announcements")
@jwt_required()
@require_admin
def admin_announcements():
    query = Announcement.query.order_by(Announcement.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))


@admin_bp.post("/admin/announcements")
@jwt_required()
@require_admin
@require_permission("announcements:write")
def create_announcement():
    user = _current_user()
    data = request.get_json(silent=True) or {}
    announcement = Announcement(
        title=data.get("title", ""),
        body=data.get("body"),
        image_url=data.get("image_url"),
        status=data.get("status", "draft"),
        target_audience=data.get("target_audience", "all"),
        created_by=user.id,
    )
    if data.get("publish_date"):
        announcement.publish_date = datetime.fromisoformat(data["publish_date"])
    if data.get("expiry_date"):
        announcement.expiry_date = datetime.fromisoformat(data["expiry_date"])
    db.session.add(announcement)
    db.session.commit()
    log_audit(user, "announcement_create", "announcement", announcement.id, data)
    return success_response({"announcement": announcement.to_dict()}, "Announcement created", 201)


@admin_bp.patch("/admin/announcements/<int:announcement_id>")
@jwt_required()
@require_admin
@require_permission("announcements:write")
def update_announcement(announcement_id):
    user = _current_user()
    announcement = db.session.get(Announcement, announcement_id)
    if not announcement:
        return error_response("not_found", "Announcement not found", 404)
    data = request.get_json(silent=True) or {}
    for field in ("title", "body", "image_url", "status", "target_audience"):
        if field in data:
            setattr(announcement, field, data[field])
    if "publish_date" in data and data["publish_date"]:
        announcement.publish_date = datetime.fromisoformat(data["publish_date"])
    if "expiry_date" in data and data["expiry_date"]:
        announcement.expiry_date = datetime.fromisoformat(data["expiry_date"])
    announcement.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    log_audit(user, "announcement_update", "announcement", announcement.id, data)
    return success_response({"announcement": announcement.to_dict()}, "Announcement updated")


# ---------- Admin users ----------
@admin_bp.get("/admin/users")
@jwt_required()
@require_admin
@require_permission("users:read")
def admin_users():
    query = User.query.filter(User.role.in_(("super_admin", "operations_admin", "support_admin", "finance_admin", "read_only_admin"))).order_by(User.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))


@admin_bp.post("/admin/users")
@jwt_required()
@require_admin
@require_permission("users:write")
def create_admin_user():
    user = _current_user()
    data = request.get_json(silent=True) or {}
    for field in ("email", "password", "role"):
        if not data.get(field):
            return error_response("validation_error", f"Missing {field}", 400)
    if User.query.filter_by(email=data["email"]).first():
        return error_response("already_exists", "Email already registered", 409)
    admin = User(
        email=data["email"],
        password_hash=__import__("werkzeug.security", fromlist=["generate_password_hash"]).generate_password_hash(data["password"]),
        role=data["role"],
        account_status="active",
    )
    db.session.add(admin)
    db.session.commit()
    log_audit(user, "admin_user_create", "user", admin.id, {"email": data["email"], "role": data["role"]})
    return success_response({"user": admin.to_dict()}, "Admin user created", 201)


# ---------- Audit logs ----------
@admin_bp.get("/admin/audit-logs")
@jwt_required()
@require_admin
@require_permission("audit:read")
def admin_audit_logs():
    query = AuditLog.query.order_by(AuditLog.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))
