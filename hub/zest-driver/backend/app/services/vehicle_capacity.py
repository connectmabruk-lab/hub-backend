from decimal import Decimal


def maximum_vehicle_weight_kg(vehicle_category):
    category = (vehicle_category or "").lower()
    if any(term in category for term in ("motor", "bike", "motorcycle")):
        return Decimal("30")
    if any(term in category for term in ("truck", "trailer", "lorry")):
        return Decimal("20000")
    return Decimal("1500")


def can_carry_parcel(driver, trip):
    return (
        driver is not None
        and trip.parcel_weight_kg is not None
        and Decimal(str(trip.parcel_weight_kg)) <= maximum_vehicle_weight_kg(driver.vehicle_category)
    )
