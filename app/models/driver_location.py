from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class DriverLocation(db.Model):
    __tablename__ = "driver_locations"

    id = db.Column(db.Integer, primary_key=True)
    driver_id = db.Column(
        db.Integer,
        db.ForeignKey("drivers.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    trip_id = db.Column(
        db.Integer,
        db.ForeignKey("trips.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    latitude = db.Column(db.Numeric(10, 7), nullable=False)
    longitude = db.Column(db.Numeric(10, 7), nullable=False)
    accuracy_meters = db.Column(db.Numeric(8, 2), nullable=True)
    remaining_distance_meters = db.Column(db.Integer, nullable=True)
    remaining_duration_seconds = db.Column(db.Integer, nullable=True)
    route_polyline = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    driver = db.relationship("Driver")
    trip = db.relationship("Trip")

    def to_dict(self):
        updated_at = self.updated_at
        if updated_at and updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        return {
            "latitude": float(self.latitude),
            "longitude": float(self.longitude),
            "accuracy_meters": float(self.accuracy_meters) if self.accuracy_meters is not None else None,
            "remaining_distance_meters": self.remaining_distance_meters,
            "remaining_duration_seconds": self.remaining_duration_seconds,
            "route_polyline": self.route_polyline,
            "updated_at": updated_at.isoformat() if updated_at else None,
        }
