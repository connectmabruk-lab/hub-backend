from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR

from app.models.app_settings import AppSettings


DEFAULT_RATE_PER_STARTED_MILE_KSH = Decimal("100")
METERS_PER_MILE = Decimal("1609.344")
NEGOTIATION_TOLERANCE = Decimal("0.10")


class PricingConfigurationError(ValueError):
    pass


def calculate_delivery_price(distance_meters):
    try:
        distance = Decimal(str(distance_meters))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError("A valid route distance is required") from error
    if not distance.is_finite() or distance <= 0:
        raise ValueError("A valid route distance is required")

    rate = _rate_per_started_mile()
    billable_miles = int((distance / METERS_PER_MILE).to_integral_value(rounding=ROUND_CEILING))
    quote = int((rate * billable_miles).to_integral_value(rounding=ROUND_CEILING))
    minimum = int((Decimal(quote) * (1 - NEGOTIATION_TOLERANCE)).to_integral_value(rounding=ROUND_CEILING))
    maximum = int((Decimal(quote) * (1 + NEGOTIATION_TOLERANCE)).to_integral_value(rounding=ROUND_FLOOR))
    return {
        "billable_miles": billable_miles,
        "rate_per_mile_ksh": rate,
        "delivery_fee_ksh": quote,
        "minimum_delivery_fee_ksh": minimum,
        "maximum_delivery_fee_ksh": maximum,
    }


def amount_within_delivery_bounds(amount_ksh, minimum_ksh, maximum_ksh):
    if isinstance(amount_ksh, bool) or not isinstance(amount_ksh, int):
        return False
    return minimum_ksh <= amount_ksh <= maximum_ksh


def _rate_per_started_mile():
    setting = AppSettings.query.filter_by(setting_key="delivery_rate_per_started_mile_ksh").first()
    if setting is None or setting.setting_value is None:
        return DEFAULT_RATE_PER_STARTED_MILE_KSH
    try:
        rate = Decimal(setting.setting_value)
    except (InvalidOperation, TypeError, ValueError) as error:
        raise PricingConfigurationError("Delivery rate setting is invalid") from error
    if not rate.is_finite() or rate <= 0:
        raise PricingConfigurationError("Delivery rate setting must be greater than zero")
    return rate
