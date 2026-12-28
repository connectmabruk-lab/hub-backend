import hashlib
import json
import os
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from flask import Blueprint, current_app, request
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
