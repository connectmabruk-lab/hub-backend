from flask import Blueprint, jsonify
from config import Config


health_bp = Blueprint("health", __name__)


@health_bp.get("/api/v1/health")
def health():
    return jsonify({"status": "ok", "service": "zest-driver-api"})


@health_bp.get("/api/v1/integrations/status")
def integrations_status():
    return jsonify(Config.integration_status())
