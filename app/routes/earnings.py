from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user import User
from app.models.driver import Driver
from app.models.earnings import Earnings
from app.utils.responses import success_response, error_response, paginate
from app.security.decorators import require_driver
from datetime import datetime, timezone
from sqlalchemy import func, extract

earnings_bp = Blueprint("earnings", __name__)


def _current_driver():
    user_id = int(get_jwt_identity())
    user = db.session.get(User, user_id)
    return user, user.driver if user else None


@earnings_bp.get("/earnings")
@jwt_required()
def list_earnings():
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    query = Earnings.query.filter_by(driver_id=driver.id).order_by(Earnings.created_at.desc())
    page = request.args.get("page", 1)
    per_page = request.args.get("per_page", 20)
    return success_response(paginate(query, page, per_page))


@earnings_bp.get("/earnings/summary")
@jwt_required()
def summary():
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    total_gross = db.session.query(func.coalesce(func.sum(Earnings.gross_amount_cents), 0)).filter(
        Earnings.driver_id == driver.id
    ).scalar() or 0
    total_deduction = db.session.query(func.coalesce(func.sum(Earnings.deduction_amount_cents), 0)).filter(
        Earnings.driver_id == driver.id
    ).scalar() or 0
    total_net = db.session.query(func.coalesce(func.sum(Earnings.net_amount_cents), 0)).filter(
        Earnings.driver_id == driver.id
    ).scalar() or 0
    return success_response({
        "gross_amount_cents": int(total_gross),
        "deduction_amount_cents": int(total_deduction),
        "net_amount_cents": int(total_net),
    })


@earnings_bp.get("/earnings/chart")
@jwt_required()
def chart():
    user, driver = _current_driver()
    if not driver:
        return error_response("not_found", "Driver profile not found", 404)
    range_param = request.args.get("range", "day")
    now = datetime.now(timezone.utc)
    if range_param == "week":
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        from datetime import timedelta
        start = start - timedelta(days=6)
        group = func.strftime("%Y-%m-%d", Earnings.created_at)
        rows = db.session.query(
            group, func.coalesce(func.sum(Earnings.net_amount_cents), 0)
        ).filter(
            Earnings.driver_id == driver.id,
            Earnings.created_at >= start,
        ).group_by(group).order_by(group).all()
        data = [{"label": r[0], "net_amount_cents": int(r[1] or 0)} for r in rows]
    elif range_param == "month":
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        group = func.strftime("%Y-%m-%d", Earnings.created_at)
        rows = db.session.query(
            group, func.coalesce(func.sum(Earnings.net_amount_cents), 0)
        ).filter(
            Earnings.driver_id == driver.id,
            Earnings.created_at >= start,
        ).group_by(group).order_by(group).all()
        data = [{"label": r[0], "net_amount_cents": int(r[1] or 0)} for r in rows]
    else:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        group = func.strftime("%H:00", Earnings.created_at)
        rows = db.session.query(
            group, func.coalesce(func.sum(Earnings.net_amount_cents), 0)
        ).filter(
            Earnings.driver_id == driver.id,
            Earnings.created_at >= start,
        ).group_by(group).order_by(group).all()
        data = [{"label": r[0], "net_amount_cents": int(r[1] or 0)} for r in rows]
    return success_response({"range": range_param, "data": data})
