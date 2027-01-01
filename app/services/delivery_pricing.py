from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR


def amount_within_delivery_bounds(amount_ksh, minimum_ksh, maximum_ksh):
    if isinstance(amount_ksh, bool) or not isinstance(amount_ksh, int):
        return False
    if minimum_ksh is None or maximum_ksh is None:
        return False
    return minimum_ksh <= amount_ksh <= maximum_ksh


def negotiation_bounds(delivery_fee_ksh):
    fee = Decimal(str(delivery_fee_ksh))
    return (
        int((fee * Decimal("0.9")).to_integral_value(rounding=ROUND_CEILING)),
        int((fee * Decimal("1.1")).to_integral_value(rounding=ROUND_FLOOR)),
    )
