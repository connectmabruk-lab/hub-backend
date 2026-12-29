from app.extensions import db
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc)


ANNOUNCEMENT_STATUS = ("draft", "published", "archived")


class Announcement(db.Model):
    __tablename__ = "announcements"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    body = db.Column(db.Text, nullable=True)
    image_url = db.Column(db.String(500), nullable=True)
    status = db.Column(db.String(50), nullable=False, default="draft", index=True)
    publish_date = db.Column(db.DateTime, nullable=True, index=True)
    expiry_date = db.Column(db.DateTime, nullable=True, index=True)
    target_audience = db.Column(db.String(100), nullable=True, default="all")
    created_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    creator = db.relationship("User", foreign_keys=[created_by])

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "body": self.body,
            "image_url": self.image_url,
            "status": self.status,
            "publish_date": self.publish_date.isoformat() if self.publish_date else None,
            "expiry_date": self.expiry_date.isoformat() if self.expiry_date else None,
            "target_audience": self.target_audience,
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
