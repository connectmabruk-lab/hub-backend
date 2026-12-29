from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.driver import Driver
from app.models.quest import Quest
from app.models.driver_quest import DriverQuest
from app.utils.responses import success_response, error_response
from app.security.decorators import require_driver
from datetime import datetime, timezone
from sqlalchemy import or_

quests_bp = Blueprint("quests", __name__)


def _current_driver():
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    return user, user.driver if user else None


@quests_bp.get("/quests")
@jwt_required()
def list_quests():
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    now = datetime.now(timezone.utc)
    quests = Quest.query.filter(
        Quest.publication_status == "published",
        Quest.start_date <= now,
        or_(Quest.end_date.is_(None), Quest.end_date >= now),
    ).all()
    driver_quests = {dq.quest_id: dq.to_dict() for dq in DriverQuest.query.filter_by(driver_id=driver.id).all()}
    result = []
    for q in quests:
        item = q.to_dict()
        dq = driver_quests.get(q.id)
        item["my_progress"] = dq.get("progress", 0) if dq else 0
        item["my_status"] = dq.get("completion_status", "not_joined") if dq else "not_joined"
        result.append(item)
    return success_response(result)


@quests_bp.get("/quests/<int:quest_id>")
@jwt_required()
def get_quest(quest_id):
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    quest = db.session.get(Quest, quest_id)
    if not quest:
        return error_response("not_found", "Quest not found", 404)
    dq = DriverQuest.query.filter_by(driver_id=driver.id, quest_id=quest_id).first()
    item = quest.to_dict()
    item["my_progress"] = dq.progress if dq else 0
    item["my_status"] = dq.completion_status if dq else "not_joined"
    return success_response({"quest": item})


@quests_bp.get("/quests/my-progress")
@jwt_required()
def my_progress():
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    dqs = DriverQuest.query.filter_by(driver_id=driver.id).all()
    return success_response([dq.to_dict() for dq in dqs])


@quests_bp.post("/quests/<int:quest_id>/join")
@jwt_required()
def join_quest(quest_id):
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    quest = db.session.get(Quest, quest_id)
    if not quest:
        return error_response("not_found", "Quest not found", 404)
    if quest.publication_status != "published":
        return error_response("not_available", "Quest is not available", 400)
    existing = DriverQuest.query.filter_by(driver_id=driver.id, quest_id=quest_id).first()
    if existing:
        return success_response({"quest": quest.to_dict(), "driver_quest": existing.to_dict()}, "Already joined")
    dq = DriverQuest(driver_id=driver.id, quest_id=quest_id, progress=0, completion_status="active")
    db.session.add(dq)
    db.session.commit()
    return success_response({"quest": quest.to_dict(), "driver_quest": dq.to_dict()}, "Joined quest", 201)
