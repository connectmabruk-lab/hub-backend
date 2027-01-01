from datetime import datetime, timezone

from app.extensions import db
from app.models.negotiation import NegotiationOffer
from app.models.notification import Notification
from app.models.trip import DeliveryStatusHistory


def create_offer(negotiation, offered_by, recipient_role, amount_ksh, message=None):
    offer = negotiation.offers[-1] if negotiation.offers else None
    if offer and offer.status == "pending":
        offer.status = "superseded"
    offer = NegotiationOffer(
        negotiation_id=negotiation.id,
        offered_by=offered_by,
        recipient_role=recipient_role,
        amount_cents=amount_ksh * 100,
        message=message,
        status="pending",
    )
    negotiation.current_offer_cents = offer.amount_cents
    negotiation.status = "open"
    db.session.add(offer)
    return offer


def serialize_negotiation(negotiation):
    offers = sorted(negotiation.offers, key=lambda offer: (offer.created_at, offer.id))
    events = []
    for index, offer in enumerate(offers):
        actor_role = _public_role(offer.offered_by)
        action = "offer" if index == 0 else "counteroffer"
        if offer.status == "accepted":
            actor_role = _public_role(offer.responded_by_role or actor_role)
            action = "accept"
        elif offer.status == "declined":
            actor_role = _public_role(offer.responded_by_role or actor_role)
            action = "reject"
        elif offer.status == "withdrawn":
            actor_role = _public_role(offer.responded_by_role or actor_role)
            action = "withdraw"
        events.append({
            "id": offer.id,
            "actor_user_id": _actor_user_id(negotiation, actor_role),
            "actor_name": _actor_name(negotiation, actor_role),
            "actor_role": actor_role,
            "action": action,
            "amount_ksh": offer.amount_cents // 100,
            "offer_event_id": offer.id,
            "recipient_role": offer.recipient_role,
            "status": offer.status,
            "created_at": offer.created_at.isoformat() if offer.created_at else None,
        })

    current = events[-1] if events else None
    awaiting_role = None
    if negotiation.status in ("open", "awaiting_driver") and negotiation.offers:
        awaiting_role = _public_role(negotiation.offers[-1].recipient_role)

    return {
        "id": negotiation.id,
        "driver_id": negotiation.driver_id,
        "driver_name": negotiation.driver.full_name if negotiation.driver else None,
        "status": negotiation.status,
        "current_offer": current,
        "current_offer_accepted_by": (
            [_public_role(negotiation.offers[-1].responded_by_role)]
            if negotiation.offers and negotiation.offers[-1].status == "accepted"
            else []
        ),
        "awaiting_role": awaiting_role,
        "agreed_price_ksh": (
            negotiation.current_offer_cents // 100
            if negotiation.status in ("agreed", "assigned") and negotiation.current_offer_cents is not None
            else None
        ),
        "initial_offer_ksh": negotiation.trip.proposed_price_ksh,
        "minimum_price_ksh": negotiation.trip.minimum_delivery_fee_ksh,
        "maximum_price_ksh": negotiation.trip.maximum_delivery_fee_ksh,
        "history": events,
    }


def notify_user(user_id, title, message):
    db.session.add(Notification(
        user_id=user_id,
        title=title,
        message=message,
        notification_type="trip",
    ))


def record_trip_status(trip, new_status, actor_user_id):
    if trip.trip_status == new_status:
        return
    db.session.add(DeliveryStatusHistory(
        trip_id=trip.id,
        actor_user_id=actor_user_id,
        previous_status=trip.trip_status,
        status=new_status,
    ))
    trip.trip_status = new_status
    if new_status in ("in_transit", "in_progress") and trip.started_at is None:
        trip.started_at = datetime.now(timezone.utc)
    if new_status in ("delivered", "completed"):
        trip.completed_at = datetime.now(timezone.utc)


def _public_role(role):
    return {"sender": "customer", "operator": "operator"}.get(role, role)


def _actor_name(negotiation, role):
    if role in ("sender", "customer"):
        return negotiation.trip.sender_name or "Customer"
    if role == "driver":
        return negotiation.driver.full_name if negotiation.driver else None
    return "Operator"


def _actor_user_id(negotiation, role):
    if role in ("sender", "customer"):
        return negotiation.sender_id
    if role == "driver" and negotiation.driver:
        return negotiation.driver.user_id
    return None
