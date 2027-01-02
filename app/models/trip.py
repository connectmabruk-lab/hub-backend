from app.extensions import db
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc)


TRIP_STATUSES = (
    "requested", "pending_negotiation", "awaiting_operator", "counteroffered",
    "awaiting_driver", "driver_assigned", "pickup_in_progress", "accepted",
    "arrived", "picked_up", "in_transit", "in_progress", "delivered",
    "completed", "cancelled",
)


class Trip(db.Model):
    __tablename__ = "trips"

    id = db.Column(db.Integer, primary_key=True)
    driver_id = db.Column(db.Integer, db.ForeignKey("drivers.id", ondelete="SET NULL"), nullable=True, index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    order_reference = db.Column(db.String(32), nullable=True)
    order_type = db.Column(db.String(20), nullable=False, default="ride", index=True)
    pickup_location = db.Column(db.String(255), nullable=False)
    destination = db.Column(db.String(255), nullable=False)
    pickup_latitude = db.Column(db.Numeric(10, 7), nullable=True)
    pickup_longitude = db.Column(db.Numeric(10, 7), nullable=True)
    pickup_place_id = db.Column(db.String(512), nullable=True)
    destination_latitude = db.Column(db.Numeric(10, 7), nullable=True)
    destination_longitude = db.Column(db.Numeric(10, 7), nullable=True)
    destination_place_id = db.Column(db.String(512), nullable=True)
    trip_status = db.Column(db.String(50), nullable=False, default="requested", index=True)
    fare_amount_cents = db.Column(db.BigInteger, nullable=False, default=0)
    route_distance_meters = db.Column(db.Integer, nullable=True)
    distance_miles = db.Column(db.Numeric(10, 4), nullable=True)
    billable_miles = db.Column(db.Integer, nullable=True)
    rate_per_mile_ksh = db.Column(db.Numeric(8, 2), nullable=True)
    delivery_fee_ksh = db.Column(db.Integer, nullable=True)
    required_vehicle_category = db.Column(db.String(50), nullable=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True)
    original_delivery_fee_ksh = db.Column(db.Integer, nullable=True)
    proposed_price_ksh = db.Column(db.Integer, nullable=True)
    minimum_delivery_fee_ksh = db.Column(db.Integer, nullable=True)
    maximum_delivery_fee_ksh = db.Column(db.Integer, nullable=True)
    agreed_delivery_fee_ksh = db.Column(db.Integer, nullable=True)
    negotiation_status = db.Column(db.String(30), nullable=True)
    confirmed_at = db.Column(db.DateTime, nullable=True)
    quest_published_at = db.Column(db.DateTime, nullable=True)
    delivery_quote_id = db.Column(db.Integer, db.ForeignKey("delivery_quotes.id", ondelete="SET NULL"), nullable=True, unique=True)
    parcel_photo_url = db.Column(db.String(1000), nullable=True)
    route_duration_seconds = db.Column(db.Integer, nullable=True)
    route_polyline = db.Column(db.Text, nullable=True)
    parcel_category = db.Column(db.String(80), nullable=True)
    parcel_weight_kg = db.Column(db.Numeric(18, 6), nullable=True)
    parcel_description = db.Column(db.Text, nullable=True)
    is_fragile = db.Column(db.Boolean, nullable=False, default=False)
    sender_name = db.Column(db.String(255), nullable=True)
    sender_phone = db.Column(db.String(50), nullable=True)
    recipient_name = db.Column(db.String(255), nullable=True)
    recipient_phone = db.Column(db.String(50), nullable=True)
    pickup_instructions = db.Column(db.Text, nullable=True)
    delivery_instructions = db.Column(db.Text, nullable=True)
    idempotency_key = db.Column(db.String(100), nullable=True)
    started_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    driver = db.relationship("Driver", back_populates="trips")
    vehicle = db.relationship("Vehicle", back_populates="trips")
    customer = db.relationship("User", foreign_keys=[customer_id])
    earnings = db.relationship("Earnings", back_populates="trip", cascade="all, delete-orphan")
    delivery_quote = db.relationship("DeliveryQuote")
    negotiations = db.relationship(
        "Negotiation",
        back_populates="trip",
        order_by="(Negotiation.updated_at, Negotiation.id)",
    )
    status_history = db.relationship(
        "DeliveryStatusHistory",
        back_populates="trip",
        order_by="DeliveryStatusHistory.created_at",
        cascade="all, delete-orphan",
    )
    negotiation_events = db.relationship(
        "ParcelNegotiationEvent",
        back_populates="trip",
        cascade="all, delete-orphan",
        order_by="ParcelNegotiationEvent.created_at, ParcelNegotiationEvent.id",
    )

    __table_args__ = (
        db.Index("ix_trips_driver_status", "driver_id", "trip_status"),
        db.Index("ix_trips_customer_created", "customer_id", "created_at"),
        db.Index("ix_trips_queue", "order_type", "trip_status", "driver_id"),
        db.UniqueConstraint("order_reference", name="uq_trips_order_reference"),
        db.UniqueConstraint("customer_id", "idempotency_key", name="uq_trip_customer_idempotency"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "driver_id": self.driver_id,
            "customer_id": self.customer_id,
            "order_reference": self.order_reference,
            "order_type": self.order_type,
            "vehicle_type": (
                self.vehicle.vehicle_type
                if self.vehicle
                else self.driver.vehicle_category
                if self.driver
                else self.required_vehicle_category
            ),
            "pickup_location": self.pickup_location,
            "destination": self.destination,
            "pickup_latitude": float(self.pickup_latitude) if self.pickup_latitude is not None else None,
            "pickup_longitude": float(self.pickup_longitude) if self.pickup_longitude is not None else None,
            "pickup_place_id": self.pickup_place_id,
            "destination_latitude": float(self.destination_latitude) if self.destination_latitude is not None else None,
            "destination_longitude": float(self.destination_longitude) if self.destination_longitude is not None else None,
            "destination_place_id": self.destination_place_id,
            "trip_status": self.trip_status,
            "fare_amount_cents": self.fare_amount_cents,
            "route_distance_meters": self.route_distance_meters,
            "distance_miles": float(self.distance_miles) if self.distance_miles is not None else None,
            "billable_miles": self.billable_miles,
            "rate_per_mile_ksh": float(self.rate_per_mile_ksh) if self.rate_per_mile_ksh is not None else None,
            "delivery_fee_ksh": self.delivery_fee_ksh,
            "required_vehicle_category": self.required_vehicle_category,
            "vehicle_id": self.vehicle_id,
            "vehicle": self.vehicle.to_dict() if self.vehicle else None,
            "original_delivery_fee_ksh": self.original_delivery_fee_ksh,
            "proposed_price_ksh": self.proposed_price_ksh,
            "minimum_delivery_fee_ksh": self.minimum_delivery_fee_ksh,
            "maximum_delivery_fee_ksh": self.maximum_delivery_fee_ksh,
            "agreed_delivery_fee_ksh": self.agreed_delivery_fee_ksh,
            "negotiation_status": self.negotiation_status,
            "confirmed_at": self.confirmed_at.isoformat() if self.confirmed_at else None,
            "quest_published_at": self.quest_published_at.isoformat() if self.quest_published_at else None,
            "parcel_photo_url": self.parcel_photo_url,
            "route_duration_seconds": self.route_duration_seconds,
            "route_polyline": self.route_polyline,
            "parcel_category": self.parcel_category,
            "parcel_weight_kg": float(self.parcel_weight_kg) if self.parcel_weight_kg is not None else None,
            "parcel_description": self.parcel_description,
            "is_fragile": self.is_fragile,
            "sender_name": self.sender_name,
            "sender_phone": self.sender_phone,
            "recipient_name": self.recipient_name,
            "recipient_phone": self.recipient_phone,
            "pickup_instructions": self.pickup_instructions,
            "delivery_instructions": self.delivery_instructions,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class DeliveryQuote(db.Model):
    __tablename__ = "delivery_quotes"

    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    pickup_place_id = db.Column(db.String(512), nullable=False)
    destination_place_id = db.Column(db.String(512), nullable=False)
    distance_meters = db.Column(db.Integer, nullable=False)
    distance_miles = db.Column(db.Numeric(10, 4), nullable=False)
    billable_miles = db.Column(db.Integer, nullable=False)
    rate_per_mile_ksh = db.Column(db.Numeric(12, 2), nullable=False)
    delivery_fee_ksh = db.Column(db.Integer, nullable=False)
    minimum_delivery_fee_ksh = db.Column(db.Integer, nullable=False)
    maximum_delivery_fee_ksh = db.Column(db.Integer, nullable=False)
    duration_seconds = db.Column(db.Integer, nullable=False)
    route_polyline = db.Column(db.Text, nullable=False)
    pickup = db.Column(db.JSON, nullable=False)
    destination = db.Column(db.JSON, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)


class DeliveryStatusHistory(db.Model):
    __tablename__ = "delivery_status_history"

    id = db.Column(db.Integer, primary_key=True)
    trip_id = db.Column(db.Integer, db.ForeignKey("trips.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    previous_status = db.Column(db.String(50), nullable=True)
    status = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    trip = db.relationship("Trip", back_populates="status_history")

    def to_dict(self):
        return {
            "id": self.id,
            "trip_id": self.trip_id,
            "actor_user_id": self.actor_user_id,
            "previous_status": self.previous_status,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
