import json
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.driver import Driver
from app.models.trip import Trip
from app.models.negotiation import Negotiation
from app.models.earnings import Earnings
from app.models.quest import Quest
from app.models.announcement import Announcement
from app.models.app_settings import AppSettings
from app.models.audit_log import AuditLog
from app.models.notification import Notification
from app.security.decorators import require_admin, require_permission
from app.utils.responses import success_response, error_response, paginate
from app.services.audit_service import log_audit
from app.services.negotiation_service import serialize_negotiation
from app.services.vehicle_capacity import normalize_vehicle_category
from app.services.private_documents import has_required_driver_documents
from app.utils.validators import validate_phone
from datetime import datetime, timezone
from sqlalchemy import func, or_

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
    query = Driver.query.join(User, Driver.user_id == User.id).order_by(Driver.created_at.desc())
    status = request.args.get("status")
    if status:
        query = query.filter(Driver.verification_status == status)
    search = request.args.get("search", "").strip()
    if search:
        escaped_search = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped_search}%"
        query = query.filter(or_(
            Driver.full_name.ilike(pattern, escape="\\"),
            Driver.phone_number.ilike(pattern, escape="\\"),
            Driver.vehicle_plate.ilike(pattern, escape="\\"),
            User.email.ilike(pattern, escape="\\"),
        ))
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
    if "verification_status" in data:
        return error_response("validation_error", "Use the dedicated verification review action to change verification status", 400)
    for field in ("full_name", "phone_number", "profile_image", "availability_status"):
        if field in data:
            if field == "availability_status" and data[field] == "online" and driver.verification_status != "approved":
                return error_response("verification_required", "Only approved drivers can be set online", 403)
            setattr(driver, field, data[field])
    driver.updated_at = datetime.now(timezone.utc)
    log_audit(user, "driver_update", "driver", driver.id, data)
    db.session.commit()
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
    if driver.verification_status not in ("pending", "pending_verification"):
        return error_response("invalid_status", "Only submitted applications can be approved", 409)
    if not driver.user or driver.user.account_status != "active":
        return error_response("account_unavailable", "Only active driver accounts can be approved", 409)
    if (
        driver.age is None
        or driver.age < 18
        or not driver.full_name
        or not validate_phone(driver.phone_number or "")
        or not driver.vehicle_plate
        or normalize_vehicle_category(driver.vehicle_category) is None
        or not has_required_driver_documents(driver)
    ):
        return error_response("documents_incomplete", "Required identity and vehicle details must be complete before approval", 409)
    now = datetime.now(timezone.utc)
    driver.verification_status = "approved"
    driver.verification_reviewed_at = now
    driver.verification_reviewed_by = user.id
    driver.verification_rejection_reason = None
    driver.availability_status = "offline"
    driver.updated_at = now
    db.session.add(AuditLog(
        admin_user_id=user.id,
        action="driver_approve",
        target_type="driver",
        target_id=driver.id,
        meta_data=json.dumps({"verification_status": "approved"}),
    ))
    from app.services.notification_service import create_notification
    create_notification(
        driver.user_id,
        "driver.document_approved",
        "Driver application approved",
        "Your driver application has been approved. You can now go online.",
        resource_type="driver",
        resource_id=driver.id,
    )
    db.session.commit()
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
    data = request.get_json(silent=True)
    reason = data.get("reason") if isinstance(data, dict) else None
    if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 2000:
        return error_response("validation_error", "A rejection reason between 5 and 2,000 characters is required", 400)
    if driver.verification_status not in ("pending", "pending_verification"):
        return error_response("invalid_status", "Only submitted applications can be rejected", 409)
    now = datetime.now(timezone.utc)
    driver.verification_status = "rejected"
    driver.verification_reviewed_at = now
    driver.verification_reviewed_by = user.id
    driver.verification_rejection_reason = reason.strip()
    driver.availability_status = "offline"
    driver.updated_at = now
    db.session.add(AuditLog(
        admin_user_id=user.id,
        action="driver_reject",
        target_type="driver",
        target_id=driver.id,
        meta_data=json.dumps({"reason": reason.strip()}),
    ))
    from app.services.notification_service import create_notification
    create_notification(
        driver.user_id,
        "driver.document_rejected",
        "Driver application needs changes",
        "Your driver application was not approved. Review the reason and update your documents.",
        resource_type="driver",
        resource_id=driver.id,
        payload={"reason": reason.strip()},
    )
    db.session.commit()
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
    log_audit(user, "driver_suspend", "driver", driver.id, {})
    db.session.commit()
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
@jwt_required()
@require_admin
def admin_parcels():
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", 20))))
    except ValueError:
        page, per_page = 1, 20
    pagination = Trip.query.filter_by(order_type="parcel").order_by(Trip.created_at.desc()).paginate(
        page=page,
        per_page=per_page,
        error_out=False,
    )
    items = []
    for trip in pagination.items:
        negotiations = (
            Negotiation.query.filter_by(trip_id=trip.id)
            .order_by(Negotiation.updated_at.desc(), Negotiation.id.desc())
            .all()
        )
        negotiation = next(
            (
                item for item in negotiations
                if item.driver_id and item.status in ("open", "agreed", "assigned")
            ),
            negotiations[0] if negotiations else None,
        )
        customer = None
        sender = db.session.get(User, trip.sender_id) if trip.sender_id else None
        if sender:
            customer = sender.to_dict()
            customer.update({
                "full_name": trip.sender_name,
                "phone_number": trip.sender_phone,
            })
        items.append({
            "order": trip.to_dict(),
            "negotiation": serialize_negotiation(negotiation) if negotiation else None,
            "negotiations": [serialize_negotiation(item) for item in negotiations],
            "customer": customer,
            "driver": trip.driver.to_dict() if trip.driver else None,
        })
    return success_response({
        "items": items,
        "page": page,
        "per_page": per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
    })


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
