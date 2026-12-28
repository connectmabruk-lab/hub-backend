from functools import wraps
from flask import g, jsonify, request
from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
from app.models.user import User
from app.extensions import db


def require_driver(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        user_id = get_jwt_identity()
        user = db.session.get(User, int(user_id))
        if not user:
            return jsonify({"error": "not_found", "message": "User not found"}), 404
        g.current_user = user
        return fn(*args, **kwargs)
    return wrapper


def require_admin(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        user_id = get_jwt_identity()
        user = db.session.get(User, int(user_id))
        if not user or not user.is_admin():
            return jsonify({"error": "forbidden", "message": "Administrator access required"}), 403
        g.current_user = user
        return fn(*args, **kwargs)
    return wrapper


def require_permission(permission):
    from app.security.permissions import has_permission

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            user_id = get_jwt_identity()
            user = db.session.get(User, int(user_id))
            if not user or not user.is_admin():
                return jsonify({"error": "forbidden", "message": "Administrator access required"}), 403
            if not has_permission(user.role, permission):
                return jsonify({"error": "forbidden", "message": f"Permission '{permission}' required"}), 403
            g.current_user = user
            return fn(*args, **kwargs)
        return wrapper
    return decorator
