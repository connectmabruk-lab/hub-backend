from flask import Blueprint, request

from app.extensions import db
from app.models.vehicle import Vehicle
from app.utils.responses import success_response, error_response, paginate
from flask_jwt_extended import jwt_required
from app.security.decorators import require_admin

vehicles_bp = Blueprint("vehicles", __name__)


@vehicles_bp.get("/vehicles")
def list_vehicles():
    if Vehicle.query.count() == 0:
        from app.services.vehicle_catalog import seed_vehicle_catalog
        seed_vehicle_catalog()
    query = Vehicle.query.filter_by(is_active=True, status="active").order_by(Vehicle.id.asc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))


@vehicles_bp.get("/vehicles/<int:vehicle_id>")
def get_vehicle(vehicle_id):
    vehicle = db.session.get(Vehicle, vehicle_id)
    if not vehicle or not vehicle.is_active:
        return error_response("not_found", "Vehicle not found", 404)
    return success_response({"vehicle": vehicle.to_dict()})


@vehicles_bp.post("/vehicles")
@jwt_required()
@require_admin
def create_vehicle():
    data = request.get_json(silent=True) or {}
    required = ("manufacturer", "model", "vehicle_type", "display_name", "cargo_capacity_kg")
    if any(not isinstance(data.get(field), (str, int, float)) or data.get(field) == "" for field in required):
        return error_response("validation_error", "Manufacturer, model, vehicle type, display name, and cargo capacity are required", 400)
    from app.services.vehicle_capacity import normalize_vehicle_category
    vehicle_type = normalize_vehicle_category(str(data["vehicle_type"]))
    if vehicle_type is None:
        return error_response("validation_error", "Vehicle type must be bicycle, motorbike, van, or truck", 400)
    try:
        capacity = float(data["cargo_capacity_kg"])
    except (TypeError, ValueError):
        return error_response("validation_error", "Cargo capacity must be numeric", 400)
    if capacity <= 0:
        return error_response("validation_error", "Cargo capacity must be greater than zero", 400)
    vehicle = Vehicle.query.filter_by(vehicle_type=vehicle_type).first()
    if vehicle is None:
        vehicle = Vehicle(vehicle_type=vehicle_type)
        db.session.add(vehicle)
    vehicle.manufacturer = str(data["manufacturer"]).strip()
    vehicle.model = str(data["model"]).strip()
    vehicle.display_name = str(data["display_name"]).strip()
    vehicle.description = data.get("description")
    vehicle.image_url = data.get("image_url")
    vehicle.xray_asset_url = data.get("xray_asset_url")
    vehicle.cargo_capacity_kg = capacity
    vehicle.maximum_dimensions = data.get("maximum_dimensions")
    vehicle.status = "active"
    vehicle.is_active = True
    db.session.commit()
    return success_response({"vehicle": vehicle.to_dict()}, "Vehicle catalog updated", 200)
