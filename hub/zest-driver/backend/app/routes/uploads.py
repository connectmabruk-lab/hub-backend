from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from flask import send_file
from werkzeug.utils import secure_filename
from uuid import uuid4
from app.extensions import db
from app.models.user import User
from app.integrations.cloudinary import is_configured as cloudinary_is_configured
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
    directory = os.path.join(os.getcwd(), "instance", "private_documents", str(user.id))
    os.makedirs(directory, exist_ok=True)
    filename = f"{kind}_{uuid4().hex}.{extension}"
    path = os.path.join(directory, secure_filename(filename))
    file.save(path)
    setattr(user.driver, {
        "passport_photo": "passport_photo_path",
        "licence_front": "licence_front_path",
        "licence_back": "licence_back_path",
        "vehicle_photo": "vehicle_photo_path",
    }[kind], path)
    db.session.commit()
    return success_response({"path": path, "kind": kind}, "Document uploaded securely", 201)


@uploads_bp.get("/uploads/driver-document/<int:driver_id>/<string:document_kind>")
@jwt_required()
def get_driver_document(driver_id, document_kind):
    user = _current_user()
    if not user:
        return error_response("not_found", "User not found", 404)
    from app.models.driver import Driver
    driver = db.session.get(Driver, driver_id)
    if not driver:
        return error_response("not_found", "Driver not found", 404)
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
    if not path or not os.path.isfile(path):
        return error_response("not_found", "Document not found", 404)
    return send_file(path, conditional=True, max_age=0)
