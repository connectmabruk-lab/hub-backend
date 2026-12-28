from flask import Blueprint, jsonify
from app.services.maps_service import google_maps_configured, cloudinary_configured

maps_bp = Blueprint("maps", __name__)


@maps_bp.get("/maps/config")
def maps_config():
    return jsonify({
        "google_maps_enabled": google_maps_configured(),
        "offline_svg_available": True,
    })
