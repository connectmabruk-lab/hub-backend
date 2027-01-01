from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Negotiation(db.Model):
    __tablename__ = "delivery_marketplace_negotiations"

    id = db.Column(db.Integer, primary_key=True)
    trip_id = db.Column(db.Integer, db.ForeignKey("trips.id", ondelete="CASCADE"), nullable=False, index=True)
    driver_id = db.Column(db.Integer, db.ForeignKey("drivers.id", ondelete="CASCADE"), nullable=True, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status = db.Column(db.String(50), nullable=False, default="open", index=True)
    current_offer_cents = db.Column(db.BigInteger, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    offers = db.relationship(
        "NegotiationOffer",
        back_populates="negotiation",
        cascade="all, delete-orphan",
        order_by="NegotiationOffer.id",
    )
    trip = db.relationship("Trip", back_populates="negotiations")
    driver = db.relationship("Driver")
    sender = db.relationship("User")

    __table_args__ = (
        db.UniqueConstraint(
            "trip_id",
            "driver_id",
            name="uq_delivery_marketplace_negotiation_trip_driver",
        ),
    )


class NegotiationOffer(db.Model):
    __tablename__ = "delivery_marketplace_negotiation_offers"

    id = db.Column(db.Integer, primary_key=True)
    negotiation_id = db.Column(
        db.Integer,
        db.ForeignKey("delivery_marketplace_negotiations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    offered_by = db.Column(db.String(20), nullable=False)
    recipient_role = db.Column(db.String(20), nullable=False)
    amount_cents = db.Column(db.BigInteger, nullable=False)
    message = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(50), nullable=False, default="pending")
    responded_by_role = db.Column(db.String(20), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    negotiation = db.relationship("Negotiation", back_populates="offers")
