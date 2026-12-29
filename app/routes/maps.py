from flask import Blueprint, current_app, jsonify

maps_bp = Blueprint("maps", __name__)


@maps_bp.get("/maps/config")
def maps_config():
    return jsonify({
        "google_maps_enabled": bool(current_app.config.get("GOOGLE_MAPS_API_KEY")),
        "offline_svg_available": True,
    })
