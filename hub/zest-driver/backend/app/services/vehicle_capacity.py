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
    return VEHICLE_CAPACITIES_KG.get(category, Decimal("0"))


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
