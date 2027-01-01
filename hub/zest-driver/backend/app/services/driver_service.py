from app.models.user import User
from app.models.driver import Driver


def get_or_create_driver_for_user(user):
    driver = User.query.join(Driver, Driver.user_id == User.id).filter(User.id == user.id).first()
    if isinstance(driver, Driver):
        return driver
    driver = Driver.query.filter_by(user_id=user.id).first()
    if not driver:
        driver = Driver(
            user_id=user.id,
            full_name=user.email.split("@")[0],
            verification_status="pending",
            availability_status="offline",
        )
        from app.extensions import db
        db.session.add(driver)
        db.session.flush()
    return driver
