from app.extensions import db
from app.models.audit_log import AuditLog


def log_audit(admin_user, action, target_type=None, target_id=None, metadata=None):
    entry = AuditLog(
        admin_user_id=admin_user.id if admin_user else None,
        action=action,
        target_type=target_type,
        target_id=target_id,
        meta_data=str(metadata) if metadata is not None else None,
    )
    db.session.add(entry)
    db.session.flush()
    return entry
