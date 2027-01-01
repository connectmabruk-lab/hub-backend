from app.extensions import db
from app.models.driver import Driver
from app.models.notification import Notification
from app.models.user import User
from app.services.vehicle_capacity import can_carry_parcel


def create_notification(
    user_id,
    event_type,
    title,
    message,
    resource_type=None,
    resource_id=None,
    payload=None,
):
    notification = Notification(
        user_id=user_id,
        title=title,
        message=message,
        notification_type=_notification_category(event_type),
        event_type=event_type,
        resource_type=resource_type,
        resource_id=resource_id,
        payload=payload or {},
    )
    db.session.add(notification)
    return notification


def notify_eligible_drivers(trip, event_type, title, message):
    drivers = (
        Driver.query.join(User, Driver.user_id == User.id)
        .filter(
            User.role == "driver",
            User.account_status == "active",
            Driver.verification_status == "approved",
        )
        .all()
    )
    for driver in drivers:
        if not can_carry_parcel(driver, trip):
            continue
        create_notification(
            driver.user_id,
            event_type,
            title,
            message,
            resource_type="parcel",
            resource_id=trip.id,
            payload={"order_reference": trip.order_reference},
        )


def _notification_category(event_type):
    if event_type.startswith("quest."):
        return "quest"
    if event_type.startswith("driver.document_"):
        return "system"
    if event_type.startswith(("parcel.", "negotiation.")):
        return "trip"
    return "info"
