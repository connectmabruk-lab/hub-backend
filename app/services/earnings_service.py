from app.models.trip import Trip
from app.models.earnings import Earnings
from app.extensions import db


def calculate_earnings_for_trip(fare_amount_cents, platform_fee_percent=10):
    deduction = int(round(fare_amount_cents * platform_fee_percent / 100))
    net = fare_amount_cents - deduction
    return {
        "gross_amount_cents": fare_amount_cents,
        "deduction_amount_cents": deduction,
        "net_amount_cents": net,
    }
