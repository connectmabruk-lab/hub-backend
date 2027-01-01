import hashlib
import json
import os
import time
import uuid
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from flask import Blueprint, current_app, request, send_file
from flask_jwt_extended import get_jwt_identity, jwt_required
from app.extensions import db
from app.models.user import User
from app.integrations.cloudinary import is_configured as cloudinary_is_configured
from app.utils.responses import success_response, error_response

UPLOAD_MAX_SIZE_MB = int(os.environ.get("UPLOAD_MAX_SIZE_MB", 10))

uploads_bp = Blueprint("uploads", __name__)


def _current_user():
    return db.session.get(User, int(get_jwt_identity()))


def _image_type(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", "gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


def _private_document_directory(user_id):
    return os.path.realpath(
        os.path.join(current_app.instance_path, "private_documents", str(user_id))
    )


def _multipart_body(fields, filename, content_type, content):
    boundary = f"zest-{uuid.uuid4().hex}"
    body = bytearray()
    for name, value in fields.items():
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.extend(str(value).encode())
        body.extend(b"\r\n")
    body.extend(f"--{boundary}\r\n".encode())
    body.extend(
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode()
    )
    body.extend(f"Content-Type: {content_type}\r\n\r\n".encode())
    body.extend(content)
    body.extend(f"\r\n--{boundary}--\r\n".encode())
    return boundary, bytes(body)


def _cloudinary_image_upload(content, content_type, extension, folder="zest/parcels"):
    cloud_name = current_app.config.get("CLOUDINARY_CLOUD_NAME", "")
    api_key = current_app.config.get("CLOUDINARY_API_KEY", "")
    api_secret = current_app.config.get("CLOUDINARY_API_SECRET", "")
    timestamp = str(int(time.time()))
    public_id = uuid.uuid4().hex
    signature_payload = f"folder={folder}&public_id={public_id}&timestamp={timestamp}{api_secret}"
    signature = hashlib.sha1(signature_payload.encode()).hexdigest()
    boundary, body = _multipart_body({
        "api_key": api_key,
        "timestamp": timestamp,
        "folder": folder,
        "public_id": public_id,
        "signature": signature,
    }, f"parcel.{extension}", content_type, content)
    request_obj = Request(
        f"https://api.cloudinary.com/v1_1/{quote(cloud_name, safe='')}/image/upload",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urlopen(request_obj, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
        raise RuntimeError("The parcel photo upload service is unavailable.") from None
    secure_url = result.get("secure_url") if isinstance(result, dict) else None
    expected_prefix = f"https://res.cloudinary.com/{cloud_name}/image/upload/"
    if not isinstance(secure_url, str) or not secure_url.startswith(expected_prefix):
        raise RuntimeError("The parcel photo service returned an invalid response.")
    return secure_url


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
    max_bytes = UPLOAD_MAX_SIZE_MB * 1024 * 1024
    content = file.read(max_bytes + 1)
    if len(content) > max_bytes:
        return error_response("file_too_large", "The image exceeds the upload size limit.", 413)
    detected = _image_type(content)
    if not detected:
        return error_response("validation_error", "Upload a PNG, JPEG, GIF, or WebP image.", 400)
    if not cloudinary_is_configured():
        return error_response("not_configured", "Image uploads are not configured.", 503)
    try:
        url = _cloudinary_image_upload(content, *detected, folder="zest/profiles")
    except RuntimeError as error:
        return error_response("upload_failed", str(error), 503)
    return success_response({"url": url}, "Upload received")


@uploads_bp.post("/uploads/parcel-photo")
@jwt_required()
def upload_parcel_photo():
    user = db.session.get(User, int(get_jwt_identity()))
    if not user or user.role != "customer" or user.account_status != "active":
        return error_response("forbidden", "Customer account required", 403)
    if "file" not in request.files:
        return error_response("validation_error", "Select a parcel photo to upload.", 400)
    file = request.files["file"]
    max_bytes = UPLOAD_MAX_SIZE_MB * 1024 * 1024
    content = file.read(max_bytes + 1)
    if len(content) > max_bytes:
        return error_response("file_too_large", "The image exceeds the upload size limit.", 413)
    detected = _image_type(content)
    if not detected:
        return error_response("validation_error", "Upload a PNG, JPEG, or WebP image.", 400)
    if not cloudinary_is_configured():
        return error_response("not_configured", "Parcel photo uploads are not configured.", 503)
    try:
        url = _cloudinary_image_upload(content, *detected)
    except RuntimeError as error:
        return error_response("upload_failed", str(error), 503)
    return success_response({"url": url}, "Parcel photo uploaded", 201)


@uploads_bp.post("/uploads/driver-document")
@jwt_required()
def upload_driver_document():
    user = _current_user()
    if not user or user.role != "driver" or not user.driver:
        return error_response("forbidden", "Driver access required", 403)
    kind = (request.form.get("kind") or "").strip().lower()
    fields = {
        "passport_photo": "passport_photo_path",
        "licence_front": "licence_front_path",
        "licence_back": "licence_back_path",
        "vehicle_photo": "vehicle_photo_path",
    }
    if kind not in fields:
        return error_response("validation_error", "Invalid document type", 400)
    file = request.files.get("file")
    if not file or not file.filename:
        return error_response("validation_error", "No file provided", 400)
    max_bytes = current_app.config.get("UPLOAD_MAX_SIZE_MB", UPLOAD_MAX_SIZE_MB) * 1024 * 1024
    content = file.read(max_bytes + 1)
    if len(content) > max_bytes:
        return error_response("file_too_large", "The document exceeds the upload size limit.", 413)
    detected = _image_type(content)
    if not detected or detected[0] not in {"image/jpeg", "image/png", "image/webp"}:
        return error_response("validation_error", "Upload a JPEG, PNG, or WebP image.", 400)

    content_type, extension = detected
    directory = _private_document_directory(user.id)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    os.chmod(directory, 0o700)
    path = os.path.join(directory, f"{kind}_{uuid.uuid4().hex}.{extension}")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as document:
        document.write(content)
    driver = user.driver
    setattr(driver, fields[kind], path)
    setattr(driver, f"{kind}_uploaded_at", datetime.now(timezone.utc))
    db.session.commit()
    return success_response({"kind": kind}, "Document uploaded securely", 201)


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
    expected_directory = _private_document_directory(driver.user_id)
    if (
        not path
        or os.path.commonpath((expected_directory, os.path.realpath(path))) != expected_directory
        or not os.path.isfile(path)
    ):
        return error_response("not_found", "Document not found", 404)
    response = send_file(path, conditional=True, max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    return response
