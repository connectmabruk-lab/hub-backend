from app.extensions import db
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc)


class Driver(db.Model):
    __tablename__ = "drivers"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(255), nullable=False)
    phone_number = db.Column(db.String(50), nullable=True)
    age = db.Column(db.Integer, nullable=True)
    profile_image = db.Column(db.String(500), nullable=True)
    passport_photo_path = db.Column(db.String(500), nullable=True)
    licence_front_path = db.Column(db.String(500), nullable=True)
    licence_back_path = db.Column(db.String(500), nullable=True)
    vehicle_photo_path = db.Column(db.String(500), nullable=True)
    vehicle_plate = db.Column(db.String(50), nullable=True)
    vehicle_category = db.Column(db.String(100), nullable=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True, index=True)
    verification_status = db.Column(db.String(50), nullable=False, default="incomplete")
    verification_submitted_at = db.Column(db.DateTime, nullable=True)
    verification_reviewed_at = db.Column(db.DateTime, nullable=True)
    verification_reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verification_rejection_reason = db.Column(db.Text, nullable=True)
    passport_photo_uploaded_at = db.Column(db.DateTime, nullable=True)
    licence_front_uploaded_at = db.Column(db.DateTime, nullable=True)
    licence_back_uploaded_at = db.Column(db.DateTime, nullable=True)
    vehicle_photo_uploaded_at = db.Column(db.DateTime, nullable=True)
    availability_status = db.Column(db.String(50), nullable=False, default="offline")
    rating = db.Column(db.Numeric(3, 2), nullable=True, default=None)
    total_trips = db.Column(db.Integer, default=0, nullable=False)
    total_earnings_cents = db.Column(db.BigInteger, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    user = db.relationship("User", back_populates="driver", foreign_keys=[user_id])
    verification_reviewer = db.relationship("User", foreign_keys=[verification_reviewed_by])
    trips = db.relationship("Trip", back_populates="driver", cascade="all, delete-orphan")
    earnings = db.relationship("Earnings", back_populates="driver", cascade="all, delete-orphan")
    driver_quests = db.relationship("DriverQuest", back_populates="driver", cascade="all, delete-orphan")
    vehicle = db.relationship("Vehicle", back_populates="drivers")

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "full_name": self.full_name,
            "phone_number": self.phone_number,
            "age": self.age,
            "profile_image": self.profile_image,
            "vehicle_plate": self.vehicle_plate,
            "vehicle_category": self.vehicle_category,
            "vehicle_id": self.vehicle_id,
            "vehicle": self.vehicle.to_dict() if self.vehicle else None,
            "documents_submitted": {
                "passport_photo": bool(self.passport_photo_path),
                "licence_front": bool(self.licence_front_path),
                "licence_back": bool(self.licence_back_path),
                "vehicle_photo": bool(self.vehicle_photo_path),
            },
            "verification_status": self.verification_status,
            "verification_submitted_at": self.verification_submitted_at.isoformat() if self.verification_submitted_at else None,
            "verification_reviewed_at": self.verification_reviewed_at.isoformat() if self.verification_reviewed_at else None,
            "verification_reviewed_by": self.verification_reviewed_by,
            "verification_rejection_reason": self.verification_rejection_reason,
            "document_submission_dates": {
                "passport_photo": self.passport_photo_uploaded_at.isoformat() if self.passport_photo_uploaded_at else None,
                "licence_front": self.licence_front_uploaded_at.isoformat() if self.licence_front_uploaded_at else None,
                "licence_back": self.licence_back_uploaded_at.isoformat() if self.licence_back_uploaded_at else None,
                "vehicle_photo": self.vehicle_photo_uploaded_at.isoformat() if self.vehicle_photo_uploaded_at else None,
            },
            "availability_status": self.availability_status,
            "rating": float(self.rating) if self.rating is not None else None,
            "total_trips": self.total_trips,
            "total_earnings_cents": self.total_earnings_cents,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "user": self.user.to_dict() if self.user else None,
        }
