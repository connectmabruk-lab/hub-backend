from flask import Blueprint, current_app, jsonify

maps_bp = Blueprint("maps", __name__)


@maps_bp.get("/maps/config")
def maps_config():
    browser_api_key = current_app.config.get("GOOGLE_MAPS_BROWSER_API_KEY", "")
    return jsonify({
        "google_maps_enabled": bool(browser_api_key),
        "google_maps_browser_api_key": browser_api_key,
        "google_maps_map_id": current_app.config.get("GOOGLE_MAPS_MAP_ID", ""),
        "offline_svg_available": True,
    })
