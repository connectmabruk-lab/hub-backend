from flask import Blueprint, current_app, jsonify
from config import Config


health_bp = Blueprint("health", __name__)


@health_bp.get("/api/v1/health")
def health():
    return jsonify({"status": "ok", "service": "zest-driver-api"})


@health_bp.get("/api/v1/integrations/status")
def integrations_status():
    status = Config.integration_status()
    status["google_maps"] = {
        "configured": bool(current_app.config.get("GOOGLE_MAPS_API_KEY")),
    }
    return jsonify(status)
