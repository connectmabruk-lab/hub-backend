from decimal import Decimal


VEHICLE_CAPACITIES_KG = {
    "bicycle": Decimal("15"),
    "motorbike": Decimal("30"),
    "van": Decimal("1500"),
    "truck": Decimal("20000"),
}


def normalize_vehicle_category(vehicle_category):
    if not isinstance(vehicle_category, str):
        return None
    category = vehicle_category.strip().lower()
    category = {
        "bike": "bicycle",
        "motorcycle": "motorbike",
        "lorry": "truck",
        "trailer": "truck",
    }.get(category, category)
    return category if category in VEHICLE_CAPACITIES_KG else None


def maximum_vehicle_weight_kg(vehicle_category):
    category = normalize_vehicle_category(vehicle_category)
    if category is not None:
        from app.models.vehicle import Vehicle
        vehicle = Vehicle.query.filter_by(vehicle_type=category, is_active=True, status="active").first()
        if vehicle:
            return Decimal(str(vehicle.cargo_capacity_kg))
    return VEHICLE_CAPACITIES_KG.get(category, Decimal("0"))


def can_carry_parcel(driver, trip):
    category = normalize_vehicle_category(driver.vehicle_category) if driver else None
    required_category = normalize_vehicle_category(trip.required_vehicle_category) if trip else None
    return (
        driver is not None
        and trip is not None
        and category is not None
        and trip.parcel_weight_kg is not None
        and (trip.required_vehicle_category is None or category == required_category)
        and Decimal(str(trip.parcel_weight_kg)) <= maximum_vehicle_weight_kg(category)
    )
