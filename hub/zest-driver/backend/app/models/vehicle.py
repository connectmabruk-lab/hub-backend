from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Vehicle(db.Model):
    __tablename__ = "vehicles"

    id = db.Column(db.Integer, primary_key=True)
    manufacturer = db.Column(db.String(100), nullable=False)
    model = db.Column(db.String(100), nullable=False)
    vehicle_type = db.Column(db.String(50), unique=True, nullable=False, index=True)
    display_name = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    image_url = db.Column(db.String(1000), nullable=True)
    xray_asset_url = db.Column(db.String(1000), nullable=True)
    cargo_capacity_kg = db.Column(db.Numeric(10, 2), nullable=False)
    maximum_dimensions = db.Column(db.JSON, nullable=True)
    status = db.Column(db.String(50), nullable=False, default="active")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    drivers = db.relationship("Driver", back_populates="vehicle")
    trips = db.relationship("Trip", back_populates="vehicle")

    def to_dict(self):
        return {
            "id": self.id,
            "manufacturer": self.manufacturer,
            "model": self.model,
            "vehicle_type": self.vehicle_type,
            "display_name": self.display_name,
            "description": self.description,
            "image_url": self.image_url,
            "xray_asset_url": self.xray_asset_url,
            "cargo_capacity_kg": float(self.cargo_capacity_kg),
            "maximum_dimensions": self.maximum_dimensions,
            "status": self.status,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
