from flask import Blueprint, current_app, jsonify
from config import Config


health_bp = Blueprint("health", __name__)


@health_bp.get("/api/v1/health")
def health():
    return jsonify({"status": "ok", "service": "zest-driver-api"})


@health_bp.get("/api/v1/integrations/status")
def integrations_status():
    status = Config.integration_status()
    browser_key = current_app.config.get("GOOGLE_MAPS_BROWSER_API_KEY", "")
    server_key = current_app.config.get("GOOGLE_MAPS_SERVER_API_KEY", "")
    status["google_maps"] = {
        "configured": bool(browser_key or server_key),
        "has_browser_key": bool(browser_key),
        "has_server_key": bool(server_key),
    }
    return jsonify(status)
