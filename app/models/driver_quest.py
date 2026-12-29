from app.extensions import db
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc)


DRIVER_QUEST_STATUS = ("active", "completed")


class DriverQuest(db.Model):
    __tablename__ = "driver_quests"

    id = db.Column(db.Integer, primary_key=True)
    driver_id = db.Column(db.Integer, db.ForeignKey("drivers.id", ondelete="CASCADE"), nullable=False, index=True)
    quest_id = db.Column(db.Integer, db.ForeignKey("quests.id", ondelete="CASCADE"), nullable=False, index=True)
    progress = db.Column(db.Integer, default=0, nullable=False)
    completion_status = db.Column(db.String(50), nullable=False, default="active", index=True)
    completed_at = db.Column(db.DateTime, nullable=True)

    driver = db.relationship("Driver", back_populates="driver_quests")
    quest = db.relationship("Quest", back_populates="driver_quests")

    __table_args__ = (
        db.UniqueConstraint("driver_id", "quest_id", name="uq_driver_quest"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "driver_id": self.driver_id,
            "quest_id": self.quest_id,
            "progress": self.progress,
            "completion_status": self.completion_status,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }
