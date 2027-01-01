from datetime import datetime, timezone
from flask import Blueprint, current_app, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from flask import send_file
from werkzeug.utils import secure_filename
from uuid import uuid4
from app.extensions import db
from app.models.user import User
from app.security.permissions import has_permission
from app.integrations.cloudinary import is_configured as cloudinary_is_configured
from app.services.private_documents import private_driver_document_path
from app.utils.responses import success_response, error_response
import os

UPLOAD_ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif", "pdf"}
UPLOAD_MAX_SIZE_MB = int(os.environ.get("UPLOAD_MAX_SIZE_MB", 10))

uploads_bp = Blueprint("uploads", __name__)


def _current_user():
    return db.session.get(User, int(get_jwt_identity()))


def _allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in UPLOAD_ALLOWED_EXTENSIONS


@uploads_bp.post("/uploads/profile-image")
@jwt_required()
def upload_profile_image():
    user = _current_user()
    if not user:
        return error_response("not_found", "User not found", 404)
    if "file" not in request.files:
        return error_response("validation_error", "No file provided", 400)
    file = request.files["file"]
    if file.filename == "":
        return error_response("validation_error", "No file selected", 400)
    if not _allowed_file(file.filename):
        return error_response("validation_error", "File type not allowed", 400)
    # Server-side validation only; Cloudinary upload handled when configured
    url = None
    if cloudinary_is_configured():
        # Placeholder: real Cloudinary signed upload would go here
        url = f"https://res.cloudinary.com/placeholder/{file.filename}"
    return success_response({"url": url}, "Upload received")


@uploads_bp.post("/uploads/driver-document")
@jwt_required()
def upload_driver_document():
    user = _current_user()
    if not user or user.role != "driver" or not user.driver:
        return error_response("forbidden", "Driver access required", 403)
    kind = (request.form.get("kind") or "").strip().lower()
    allowed_kinds = {"passport_photo", "licence_front", "licence_back", "vehicle_photo"}
    if kind not in allowed_kinds:
        return error_response("validation_error", "Invalid document type", 400)
    file = request.files.get("file")
    if not file or not file.filename:
        return error_response("validation_error", "No file provided", 400)
    file.stream.seek(0, 2)
    size = file.stream.tell()
    file.stream.seek(0)
    if size > UPLOAD_MAX_SIZE_MB * 1024 * 1024:
        return error_response("validation_error", "File is too large", 413)
    mime = (file.mimetype or "").lower()
    if mime not in {"image/jpeg", "image/png", "image/webp"}:
        return error_response("validation_error", "Only JPEG, PNG, and WebP images are allowed", 400)
    extension = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[mime]
    directory = os.path.join(current_app.config["PRIVATE_DOCUMENTS_DIR"], str(user.id))
    os.makedirs(directory, exist_ok=True)
    os.chmod(directory, 0o700)
    filename = f"{kind}_{uuid4().hex}.{extension}"
    path = os.path.join(directory, secure_filename(filename))
    file.save(path)
    os.chmod(path, 0o600)
    now = datetime.now(timezone.utc)
    setattr(user.driver, {
        "passport_photo": "passport_photo_path",
        "licence_front": "licence_front_path",
        "licence_back": "licence_back_path",
        "vehicle_photo": "vehicle_photo_path",
    }[kind], path)
    setattr(user.driver, f"{kind}_uploaded_at", now)
    user.driver.verification_status = "incomplete"
    user.driver.verification_submitted_at = None
    user.driver.verification_reviewed_at = None
    user.driver.verification_reviewed_by = None
    user.driver.verification_rejection_reason = None
    user.driver.availability_status = "offline"
    db.session.commit()
    return success_response({
        "kind": kind,
        "uploaded_at": now.isoformat(),
    }, "Document uploaded securely", 201)


@uploads_bp.get("/uploads/driver-document/<int:driver_id>/<string:document_kind>")
@jwt_required()
def get_driver_document(driver_id, document_kind):
    user = _current_user()
    if not user:
        return error_response("not_found", "User not found", 404)
    if user.account_status != "active":
        return error_response("forbidden", "Active account access required", 403)
    from app.models.driver import Driver
    driver = db.session.get(Driver, driver_id)
    if not driver:
        return error_response("not_found", "Driver not found", 404)
    if user.is_admin() and not has_permission(user.role, "drivers:read"):
        return error_response("forbidden", "Driver document access is not permitted", 403)
    if not user.is_admin() and (not user.driver or user.driver.id != driver.id):
        return error_response("forbidden", "Document access denied", 403)
    fields = {
        "passport_photo": "passport_photo_path",
        "licence_front": "licence_front_path",
        "licence_back": "licence_back_path",
        "vehicle_photo": "vehicle_photo_path",
    }
    field = fields.get(document_kind)
    path = getattr(driver, field) if field else None
    canonical_path = private_driver_document_path(path, driver.user_id)
    if not canonical_path:
        return error_response("not_found", "Document not found", 404)
    response = send_file(canonical_path, conditional=True, max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
