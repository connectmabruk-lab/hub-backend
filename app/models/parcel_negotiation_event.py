from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class ParcelNegotiationEvent(db.Model):
    __tablename__ = "parcel_negotiation_events"

    id = db.Column(db.Integer, primary_key=True)
    trip_id = db.Column(
        db.Integer,
        db.ForeignKey("trips.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_role = db.Column(db.String(20), nullable=False)
    action = db.Column(db.String(20), nullable=False)
    amount_ksh = db.Column(db.Integer, nullable=True)
    offer_event_id = db.Column(
        db.Integer,
        db.ForeignKey("parcel_negotiation_events.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    trip = db.relationship("Trip", back_populates="negotiation_events")
    actor = db.relationship("User", foreign_keys=[actor_user_id])

    def to_dict(self):
        return {
            "id": self.id,
            "actor_user_id": self.actor_user_id,
            "actor_name": self.actor.full_name if self.actor else None,
            "actor_role": self.actor_role,
            "action": self.action,
            "amount_ksh": self.amount_ksh,
            "offer_event_id": self.offer_event_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
