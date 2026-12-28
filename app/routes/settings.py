from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.app_settings import AppSettings
from app.security.decorators import require_admin, require_permission
from app.utils.responses import success_response, error_response
from app.services.audit_service import log_audit
from datetime import datetime, timezone

settings_bp = Blueprint("settings", __name__)


def _current_user():
    return db.session.get(User, int(get_jwt_identity()))


@settings_bp.get("/settings/public")
def public_settings():
    settings = AppSettings.query.filter_by(is_public=True).all()
    return success_response({s.setting_key: s.setting_value for s in settings})


@settings_bp.get("/admin/settings")
@jwt_required()
@require_admin
def admin_settings():
    settings = AppSettings.query.all()
    return success_response([s.to_dict() for s in settings])


@settings_bp.patch("/admin/settings")
@jwt_required()
@require_admin
@require_permission("settings:write")
def update_settings():
    user = _current_user()
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return error_response("validation_error", "Expected a JSON object", 400)
    for key, value in data.items():
        if key.startswith("_") or key in ("password", "secret", "api_key"):
            continue
        setting = AppSettings.query.filter_by(setting_key=key).first()
        if setting:
            setting.setting_value = str(value) if value is not None else None
            setting.updated_at = datetime.now(timezone.utc)
        else:
            setting = AppSettings(setting_key=key, setting_value=str(value) if value is not None else None, is_public=False)
            db.session.add(setting)
        log_audit(user, "setting_update", "app_setting", key, {"value": value})
    db.session.commit()
    return success_response(None, "Settings updated")
