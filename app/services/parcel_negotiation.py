from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from app.extensions import db
from app.models.parcel_negotiation_event import ParcelNegotiationEvent
from app.models.trip import Trip


class ParcelNegotiationError(Exception):
    def __init__(self, code, message, status):
        super().__init__(message)
        self.code = code
        self.status = status


def parse_offer_amount(value):
    if isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not amount.is_finite() or amount < 1 or amount > 1_000_000 or amount != amount.to_integral_value():
        return None
    return int(amount)


def negotiation_snapshot(trip):
    events = list(trip.negotiation_events)
    offers = [event for event in events if event.action in ("offer", "counteroffer")]
    current_offer = offers[-1] if offers else None
    acceptances = []
    if current_offer:
        acceptances = [current_offer.actor_role, *[
            event.actor_role
            for event in events
            if event.action == "accept" and event.offer_event_id == current_offer.id
        ]]
    awaiting_role = None
    if current_offer and trip.negotiation_status != "agreed":
        other_role = "operator" if current_offer.actor_role == "customer" else "customer"
        if other_role not in acceptances:
            awaiting_role = other_role
    return {
        "status": trip.negotiation_status,
        "current_offer": current_offer.to_dict() if current_offer else None,
        "current_offer_accepted_by": acceptances,
        "awaiting_role": awaiting_role,
        "agreed_price_ksh": trip.agreed_delivery_fee_ksh,
        "history": [event.to_dict() for event in events],
    }


def process_negotiation_action(trip_id, user, actor_role, action, amount_ksh=None):
    query = Trip.query.filter_by(id=trip_id, order_type="parcel")
    if actor_role == "customer":
        query = query.filter_by(customer_id=user.id)
    trip = query.with_for_update().populate_existing().first()
    if not trip:
        raise ParcelNegotiationError("not_found", "Parcel order not found.", 404)
    if trip.negotiation_status in ("agreed", "confirmed", "rejected") or trip.trip_status in ("cancelled", "delivered", "completed"):
        raise ParcelNegotiationError("conflict", "This parcel negotiation is already closed.", 409)

    events = list(trip.negotiation_events)
    offers = [event for event in events if event.action in ("offer", "counteroffer")]
    current_offer = offers[-1] if offers else None
    if not current_offer:
        raise ParcelNegotiationError("conflict", "There is no active offer to respond to.", 409)
    if current_offer.actor_role == actor_role:
        raise ParcelNegotiationError("conflict", "Wait for the other party to respond before making another offer.", 409)

    now = datetime.now(timezone.utc)
    if action == "counteroffer":
        amount = parse_offer_amount(amount_ksh)
        if amount is None:
            raise ParcelNegotiationError("validation_error", "Enter a whole-number offer between KSh 1 and KSh 1,000,000.", 400)
        event = ParcelNegotiationEvent(
            trip_id=trip.id,
            actor_user_id=user.id,
            actor_role=actor_role,
            action="counteroffer",
            amount_ksh=amount,
            offer_event_id=current_offer.id,
            created_at=now,
        )
        trip.negotiation_status = "awaiting_customer" if actor_role == "operator" else "awaiting_operator"
        trip.trip_status = "counteroffered" if actor_role == "operator" else "awaiting_operator"
        db.session.add(event)
        message = "Counteroffer sent."
    elif action == "accept":
        event = ParcelNegotiationEvent(
            trip_id=trip.id,
            actor_user_id=user.id,
            actor_role=actor_role,
            action="accept",
            offer_event_id=current_offer.id,
            created_at=now,
        )
        trip.negotiation_status = "agreed"
        trip.trip_status = "awaiting_driver"
        trip.agreed_delivery_fee_ksh = current_offer.amount_ksh
        trip.fare_amount_cents = current_offer.amount_ksh * 100
        trip.confirmed_at = now
        db.session.add(event)
        message = "Price accepted. The booking is confirmed and awaiting a driver."
    elif action == "reject":
        event = ParcelNegotiationEvent(
            trip_id=trip.id,
            actor_user_id=user.id,
            actor_role=actor_role,
            action="reject",
            offer_event_id=current_offer.id,
            created_at=now,
        )
        trip.negotiation_status = "rejected"
        trip.trip_status = "cancelled"
        trip.completed_at = now
        db.session.add(event)
        message = "Offer rejected. The parcel booking is closed."
    else:
        raise ParcelNegotiationError("validation_error", "Choose accept, counteroffer, or reject.", 400)

    db.session.commit()
    return trip, negotiation_snapshot(trip), message
