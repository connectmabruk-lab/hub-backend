from app.extensions import db
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc)


EARNING_TYPES = ("trip_fare", "bonus", "quest_reward", "adjustment")
PAYMENT_STATUSES = ("pending", "paid", "failed", "refunded")


class Earnings(db.Model):
    __tablename__ = "earnings"

    id = db.Column(db.Integer, primary_key=True)
    driver_id = db.Column(db.Integer, db.ForeignKey("drivers.id", ondelete="CASCADE"), nullable=False, index=True)
    trip_id = db.Column(db.Integer, db.ForeignKey("trips.id", ondelete="SET NULL"), nullable=True, index=True)
    gross_amount_cents = db.Column(db.BigInteger, nullable=False, default=0)
    deduction_amount_cents = db.Column(db.BigInteger, nullable=False, default=0)
    net_amount_cents = db.Column(db.BigInteger, nullable=False, default=0)
    earning_type = db.Column(db.String(50), nullable=False, default="trip_fare", index=True)
    payment_status = db.Column(db.String(50), nullable=False, default="pending", index=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    driver = db.relationship("Driver", back_populates="earnings")
    trip = db.relationship("Trip", back_populates="earnings")

    __table_args__ = (
        db.Index("ix_earnings_driver_created", "driver_id", "created_at"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "driver_id": self.driver_id,
            "trip_id": self.trip_id,
            "gross_amount_cents": self.gross_amount_cents,
            "deduction_amount_cents": self.deduction_amount_cents,
            "net_amount_cents": self.net_amount_cents,
            "earning_type": self.earning_type,
            "payment_status": self.payment_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
