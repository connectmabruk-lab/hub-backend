from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.notification import Notification
from app.utils.responses import success_response, error_response, paginate
from app.security.decorators import require_driver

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
    return success_response(paginate(query, page, per_page))
