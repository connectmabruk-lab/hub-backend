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
    aliases = {
        "bike": "bicycle",
        "motorcycle": "motorbike",
        "motorbike": "motorbike",
        "lorry": "truck",
        "trailer": "truck",
    }
    category = aliases.get(category, category)
    return category if category in VEHICLE_CAPACITIES_KG else None


def maximum_vehicle_weight_kg(vehicle_category):
    category = normalize_vehicle_category(vehicle_category)
    if category is None:
        return Decimal("0")
    try:
        from app.models.vehicle import Vehicle
        vehicle = Vehicle.query.filter_by(vehicle_type=category, is_active=True, status="active").first()
        if vehicle:
            return Decimal(str(vehicle.cargo_capacity_kg))
    except Exception:
        # Falls back during migrations or before the vehicle catalog table exists.
        pass
    return VEHICLE_CAPACITIES_KG.get(category, Decimal("0"))


def cargo_capacity_status(vehicle_category, current_weight_kg):
    maximum = maximum_vehicle_weight_kg(vehicle_category)
    current = Decimal(str(current_weight_kg or 0))
    percentage = (current / maximum * Decimal("100")) if maximum > 0 else Decimal("100")
    if percentage <= 25:
        capacity_range = 1
    elif percentage <= 50:
        capacity_range = 2
    elif percentage <= 75:
        capacity_range = 3
    elif percentage <= 100:
        capacity_range = 4
    else:
        capacity_range = 5
    return {
        "current_weight_kg": float(current),
        "maximum_weight_kg": float(maximum),
        "remaining_kg": float(max(Decimal("0"), maximum - current)),
        "capacity_percentage": float(min(percentage, Decimal("999.99"))),
        "capacity_range": capacity_range,
        "approaching_limit": percentage >= Decimal("75") and percentage <= Decimal("100"),
        "critical": percentage > Decimal("100"),
    }


def can_carry_parcel(driver, trip):
    vehicle_category = normalize_vehicle_category(driver.vehicle_category) if driver else None
    required_category = normalize_vehicle_category(trip.required_vehicle_category) if trip else None
    return (
        driver is not None
        and trip is not None
        and vehicle_category is not None
        and trip.parcel_weight_kg is not None
        and (trip.required_vehicle_category is None or vehicle_category == required_category)
        and Decimal(str(trip.parcel_weight_kg)) <= maximum_vehicle_weight_kg(driver.vehicle_category)
    )
