from app.extensions import db
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc)


TRIP_STATUSES = ("requested", "accepted", "arrived", "picked_up", "in_progress", "completed", "cancelled")


class Trip(db.Model):
    __tablename__ = "trips"

    id = db.Column(db.Integer, primary_key=True)
    driver_id = db.Column(db.Integer, db.ForeignKey("drivers.id", ondelete="CASCADE"), nullable=True, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    pickup_location = db.Column(db.String(255), nullable=False)
    destination = db.Column(db.String(255), nullable=False)
    pickup_latitude = db.Column(db.Numeric(10, 7), nullable=True)
    pickup_longitude = db.Column(db.Numeric(10, 7), nullable=True)
    destination_latitude = db.Column(db.Numeric(10, 7), nullable=True)
    destination_longitude = db.Column(db.Numeric(10, 7), nullable=True)
    trip_status = db.Column(db.String(50), nullable=False, default="requested", index=True)
    fare_amount_cents = db.Column(db.BigInteger, nullable=False, default=0)
    started_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    driver = db.relationship("Driver", back_populates="trips")
    earnings = db.relationship("Earnings", back_populates="trip", cascade="all, delete-orphan")

    __table_args__ = (
        db.Index("ix_trips_driver_status", "driver_id", "trip_status"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "driver_id": self.driver_id,
            "pickup_location": self.pickup_location,
            "destination": self.destination,
            "pickup_latitude": float(self.pickup_latitude) if self.pickup_latitude is not None else None,
            "pickup_longitude": float(self.pickup_longitude) if self.pickup_longitude is not None else None,
            "destination_latitude": float(self.destination_latitude) if self.destination_latitude is not None else None,
            "destination_longitude": float(self.destination_longitude) if self.destination_longitude is not None else None,
            "trip_status": self.trip_status,
            "fare_amount_cents": self.fare_amount_cents,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
