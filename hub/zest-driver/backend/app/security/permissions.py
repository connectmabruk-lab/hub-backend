ROLE_PERMISSIONS = {
    "super_admin": {
        "drivers:read", "drivers:write", "drivers:approve", "drivers:suspend",
        "trips:read", "trips:write",
        "earnings:read", "earnings:write",
        "quests:read", "quests:write",
        "announcements:read", "announcements:write",
        "settings:read", "settings:write",
        "users:read", "users:write",
        "audit:read",
        "integrations:read",
    },
    "operations_admin": {
        "drivers:read", "drivers:write", "drivers:approve", "drivers:suspend",
        "trips:read", "trips:write",
        "earnings:read",
        "quests:read", "quests:write",
        "announcements:read", "announcements:write",
        "settings:read",
        "users:read",
        "audit:read",
        "integrations:read",
    },
    "support_admin": {
        "drivers:read", "drivers:write",
        "trips:read",
        "earnings:read",
        "quests:read",
        "announcements:read",
        "settings:read",
        "users:read",
        "audit:read",
    },
    "finance_admin": {
        "drivers:read",
        "trips:read",
        "earnings:read", "earnings:write",
        "quests:read",
        "announcements:read",
        "settings:read",
        "users:read",
        "audit:read",
        "integrations:read",
    },
    "read_only_admin": {
        "drivers:read",
        "trips:read",
        "earnings:read",
        "quests:read",
        "announcements:read",
        "settings:read",
        "users:read",
        "audit:read",
        "integrations:read",
    },
}

ADMIN_ROLES = ("super_admin", "operations_admin", "support_admin", "finance_admin", "read_only_admin")


def has_permission(role, permission):
    return permission in ROLE_PERMISSIONS.get(role, set())


def require_permission(permission):
    def decorator(fn):
        from functools import wraps
        from flask import g, jsonify

        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = getattr(g, "current_user", None)
            if not user or not user.is_admin():
                return jsonify({"error": "forbidden", "message": "Administrator access required"}), 403
            if not has_permission(user.role, permission):
                return jsonify({"error": "forbidden", "message": f"Permission '{permission}' required"}), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator
