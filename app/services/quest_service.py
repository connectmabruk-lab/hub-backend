from app.models.quest import Quest
from app.models.driver_quest import DriverQuest
from app.extensions import db


def get_available_quests(driver):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    quests = Quest.query.filter(
        Quest.publication_status == "published",
        Quest.start_date <= now,
        db.or_(Quest.end_date.is_(None), Quest.end_date >= now),
    ).all()
    return quests
