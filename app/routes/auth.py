from flask import Blueprint, request, jsonify, g
from flask_jwt_extended import (
    create_access_token, create_refresh_token, jwt_required, get_jwt_identity
)
from werkzeug.security import check_password_hash, generate_password_hash
from app.extensions import db, limiter
from app.models.user import User
from app.models.driver import Driver
from app.utils.responses import success_response, error_response
from app.utils.validators import validate_email, validate_password, validate_phone
from app.security.decorators import require_driver
from app.services.audit_service import log_audit
auth_bp = Blueprint("auth", __name__)


def _require_fields(data, fields):
    missing = [f for f in fields if not data.get(f)]
    if missing:
        return error_response("validation_error", f"Missing required fields: {', '.join(missing)}", 400)
    return None


@auth_bp.post("/auth/register")
@limiter.limit("10/minute")
def register():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return error_response("validation_error", "A valid JSON registration is required", 400)
    err = _require_fields(data, ["email", "password", "full_name"])
    if err:
        return err
    email = data["email"].strip().lower()
    if not validate_email(email):
        return error_response("validation_error", "Invalid email address", 400)
    if not validate_password(data["password"]):
        return error_response("validation_error", "Password must be at least 6 characters", 400)
    role = data.get("role", "driver")
    if role not in ("driver", "customer"):
        return error_response("validation_error", "Unsupported account type", 400)
    phone_number = (data.get("phone_number") or "").strip() or None
    if phone_number and not validate_phone(phone_number):
        return error_response("validation_error", "Invalid phone number", 400)
    if User.query.filter_by(email=email).first():
        return error_response("already_exists", "Email already registered", 409)
    user = User(
        email=email,
        password_hash=generate_password_hash(data["password"]),
        role=role,
        full_name=data["full_name"].strip(),
        phone_number=phone_number,
        account_status="active",
    )
    db.session.add(user)
    db.session.flush()
    driver = None
    if role == "driver":
        driver = Driver(
            user_id=user.id,
            full_name=data["full_name"].strip(),
            phone_number=phone_number,
            verification_status="pending",
            availability_status="offline",
        )
        db.session.add(driver)
    db.session.commit()
    if driver:
        log_audit(None, "driver_register", "driver", driver.id, {"email": email})
    access_token = create_access_token(identity=str(user.id))
    refresh_token = create_refresh_token(identity=str(user.id))
    return success_response({
        "user": user.to_dict(),
        "driver": driver.to_dict() if driver else None,
        "access_token": access_token,
        "refresh_token": refresh_token,
    }, "Registration successful", 201)


@auth_bp.post("/auth/login")
@limiter.limit("20/minute")
def login():
    data = request.get_json(silent=True) or {}
    err = _require_fields(data, ["email", "password"])
    if err:
        return err
    email = data["email"].strip().lower()
    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password_hash, data["password"]):
        return error_response("invalid_credentials", "Invalid email or password", 401)
    if user.account_status == "suspended":
        return error_response("account_suspended", "Account has been suspended", 403)
    access_token = create_access_token(identity=str(user.id))
    refresh_token = create_refresh_token(identity=str(user.id))
    return success_response({
        "user": user.to_dict(),
        "driver": user.driver.to_dict() if user.driver else None,
        "access_token": access_token,
        "refresh_token": refresh_token,
    }, "Login successful")


@auth_bp.post("/auth/logout")
@jwt_required()
def logout():
    return success_response(None, "Logged out")


@auth_bp.post("/auth/refresh")
@jwt_required(refresh=True)
def refresh():
    user_id = get_jwt_identity()
    access_token = create_access_token(identity=user_id)
    return success_response({"access_token": access_token}, "Token refreshed")


@auth_bp.post("/auth/forgot-password")
@limiter.limit("5/minute")
def forgot_password():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    if not validate_email(email):
        return error_response("validation_error", "Invalid email address", 400)
    return error_response(
        "not_configured",
        "Password recovery is not configured. Please contact support.",
        503,
    )


@auth_bp.post("/auth/reset-password")
@jwt_required()
def reset_password():
    data = request.get_json(silent=True) or {}
    new_password = data.get("password", "")
    if not validate_password(new_password):
        return error_response("validation_error", "Password must be at least 6 characters", 400)
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id))
    if not user:
        return error_response("not_found", "User not found", 404)
    user.password_hash = generate_password_hash(new_password)
    user.updated_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
    db.session.commit()
    return success_response(None, "Password reset successful")


@auth_bp.get("/auth/me")
@jwt_required()
def me():
    user_id = get_jwt_identity()
    user = db.session.get(User, int(user_id))
    if not user:
        return error_response("not_found", "User not found", 404)
    return success_response({
        "user": user.to_dict(),
        "driver": user.driver.to_dict() if user.driver else None,
    })
