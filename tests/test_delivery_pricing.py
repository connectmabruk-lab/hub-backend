import pytest

from app.services.delivery_service import calculate_delivery_pricing


@pytest.mark.parametrize(
    ("distance_meters", "expected_billable_miles", "expected_fee"),
    [
        (1, 1, 100),
        (1609, 1, 100),
        (1610, 2, 200),
        (3218, 2, 200),
        (3219, 3, 300),
        (4023, 3, 300),
        (4828, 3, 300),
        (4829, 4, 400),
    ],
)
def test_started_mile_pricing_uses_ceil_of_actual_meters(
    distance_meters,
    expected_billable_miles,
    expected_fee,
):
    pricing = calculate_delivery_pricing(distance_meters)

    assert pricing["billable_miles"] == expected_billable_miles
    assert pricing["delivery_fee_ksh"] == expected_fee
    assert pricing["rate_per_mile_ksh"] == "100"


@pytest.mark.parametrize("distance_meters", [0, -1, True, 1.5])
def test_started_mile_pricing_rejects_invalid_distances(distance_meters):
    with pytest.raises(ValueError):
        calculate_delivery_pricing(distance_meters)
