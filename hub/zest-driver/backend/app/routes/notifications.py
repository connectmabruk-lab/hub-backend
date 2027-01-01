from datetime import datetime, timezone
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.notification import Notification
from app.utils.responses import success_response, error_response, paginate

notifications_bp = Blueprint("notifications", __name__)


def _current_user():
    return db.session.get(User, int(get_jwt_identity()))


@notifications_bp.get("/notifications")
@jwt_required()
def list_notifications():
    user = _current_user()
    if not user:
        return error_response("not_found", "User not found", 404)
    query = Notification.query.filter_by(user_id=user.id).order_by(Notification.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    result = paginate(query, page, per_page)
    result["unread_count"] = Notification.query.filter_by(user_id=user.id, read_at=None).count()
    return success_response(result)


@notifications_bp.post("/notifications/<int:notification_id>/read")
@jwt_required()
def mark_notification_read(notification_id):
    user = _current_user()
    if not user:
        return error_response("not_found", "User not found", 404)
    notification = db.session.get(Notification, notification_id)
    if not notification or notification.user_id != user.id:
        return error_response("not_found", "Notification not found", 404)
    if notification.read_at is None:
        notification.read_at = datetime.now(timezone.utc)
        db.session.commit()
    return success_response({"notification": notification.to_dict()}, "Marked as read")
