from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required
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
