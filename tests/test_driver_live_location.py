import pytest
from flask_jwt_extended import create_access_token

from app import create_app
from app.extensions import db
from app.models.driver import Driver
from app.models.trip import Trip
from app.models.user import User
from config import Config


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret"
    JWT_SECRET_KEY = "test-jwt-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    RATELIMIT_ENABLED = False


@pytest.fixture
def tracking_client(monkeypatch):
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        driver_user = User(
            email="live-driver@example.com",
            password_hash="unused",
            role="driver",
            full_name="Live Driver",
            account_status="active",
        )
        customer = User(
            email="parcel-owner@example.com",
            password_hash="unused",
            role="customer",
            full_name="Parcel Owner",
            account_status="active",
        )
        other_customer = User(
            email="other-owner@example.com",
            password_hash="unused",
            role="customer",
            full_name="Other Owner",
            account_status="active",
        )
        db.session.add_all((driver_user, customer, other_customer))
        db.session.flush()
        driver = Driver(
            user_id=driver_user.id,
            full_name=driver_user.full_name,
            verification_status="approved",
            vehicle_category="truck",
        )
        db.session.add(driver)
        db.session.flush()
        trip = Trip(
            driver_id=driver.id,
            customer_id=customer.id,
            order_reference="ZD-LIVE-001",
            order_type="parcel",
            pickup_location="Pickup",
            destination="Destination",
            pickup_latitude=-1.2864,
            pickup_longitude=36.8172,
            destination_latitude=-1.2676,
            destination_longitude=36.8108,
            trip_status="in_transit",
        )
        db.session.add(trip)
        db.session.commit()
        tokens = {
            "driver": create_access_token(identity=str(driver_user.id)),
            "customer": create_access_token(identity=str(customer.id)),
            "other_customer": create_access_token(identity=str(other_customer.id)),
            "trip_id": trip.id,
        }
        from app.routes import trips

        monkeypatch.setattr(trips, "calculate_driving_route", lambda *args: {
            "distance_meters": 4023,
            "duration_seconds": 900,
            "route_polyline": "live-google-route",
        })
        with app.test_client() as test_client:
            yield test_client, tokens
        db.session.remove()
        db.drop_all()


def test_live_location_is_limited_to_active_driver_and_parcel_owner(tracking_client):
    client, tokens = tracking_client
    driver_headers = {"Authorization": f"Bearer {tokens['driver']}"}
    update = client.post(
        f"/api/v1/driver/trips/{tokens['trip_id']}/location",
        json={"latitude": -1.2800, "longitude": 36.8150, "accuracy_meters": 12.5},
        headers=driver_headers,
    )
    assert update.status_code == 200
    assert update.get_json()["data"]["location"]["remaining_distance_meters"] == 4023
    assert update.get_json()["data"]["location"]["route_polyline"] == "live-google-route"

    customer_headers = {"Authorization": f"Bearer {tokens['customer']}"}
    tracking = client.get("/api/v1/customer/track/ZD-LIVE-001", headers=customer_headers)
    assert tracking.status_code == 200
    assert tracking.get_json()["data"]["driver_location"]["latitude"] == -1.28

    other_headers = {"Authorization": f"Bearer {tokens['other_customer']}"}
    denied = client.get("/api/v1/customer/track/ZD-LIVE-001", headers=other_headers)
    assert denied.status_code == 404

    completed = client.patch(
        f"/api/v1/trips/{tokens['trip_id']}/status",
        json={"trip_status": "delivered"},
        headers=driver_headers,
    )
    assert completed.status_code == 200
    after_delivery = client.get("/api/v1/customer/track/ZD-LIVE-001", headers=customer_headers)
    assert after_delivery.get_json()["data"]["driver_location"] is None


def test_live_location_rejects_bad_coordinates_and_inactive_deliveries(tracking_client):
    client, tokens = tracking_client
    headers = {"Authorization": f"Bearer {tokens['driver']}"}
    invalid = client.post(
        f"/api/v1/driver/trips/{tokens['trip_id']}/location",
        json={"latitude": 91, "longitude": 36},
        headers=headers,
    )
    assert invalid.status_code == 400

    completed = client.patch(
        f"/api/v1/trips/{tokens['trip_id']}/status",
        json={"trip_status": "delivered"},
        headers=headers,
    )
    assert completed.status_code == 200
    inactive = client.post(
        f"/api/v1/driver/trips/{tokens['trip_id']}/location",
        json={"latitude": -1.28, "longitude": 36.815},
        headers=headers,
    )
    assert inactive.status_code == 409
