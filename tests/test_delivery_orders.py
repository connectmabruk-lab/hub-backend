import pytest
import json

from config import Config
from app import create_app
from app.extensions import db


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret"
    JWT_SECRET_KEY = "test-jwt-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    RATELIMIT_ENABLED = False


@pytest.fixture
def client(monkeypatch):
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        with app.test_client() as test_client:
            yield test_client
        db.session.remove()
        db.drop_all()


def register_customer(client):
    response = client.post("/api/v1/auth/register", json={
        "email": "customer@example.com",
        "password": "securepass",
        "full_name": "Amina Customer",
        "phone_number": "+254712345678",
        "role": "customer",
    })
    assert response.status_code == 201
    data = response.get_json()["data"]
    return data["access_token"], data["user"]


def route_request():
    return {
        "pickup_address": "Nairobi CBD, Kenya",
        "pickup_latitude": -1.2864,
        "pickup_longitude": 36.8172,
        "destination_address": "Westlands, Nairobi, Kenya",
        "destination_latitude": -1.2676,
        "destination_longitude": 36.8108,
    }


def order_request(token, idempotency_key="a-real-idempotency-key-001"):
    return {
        **route_request(),
        "quote_token": token,
        "idempotency_key": idempotency_key,
        "parcel_category": "small_package",
        "parcel_weight_kg": 0.5,
        "sender_name": "Amina Customer",
        "sender_phone": "+254712345678",
        "recipient_name": "Brian Recipient",
        "recipient_phone": "0712345678",
        "delivery_instructions": "Call when you arrive.",
    }


def test_customer_order_uses_signed_server_quote_and_is_idempotent(client, monkeypatch):
    from app.routes import customer

    monkeypatch.setattr(customer, "calculate_delivery_quote", lambda *args: {
        "distance_meters": 4023,
        "distance_miles": "2.5000",
        "rate_per_mile_ksh": "100",
        "delivery_fee_ksh": 250,
        "duration_seconds": 900,
        "route_polyline": "encoded-route",
    })
    access_token, user = register_customer(client)
    headers = {"Authorization": f"Bearer {access_token}"}

    quote_response = client.post("/api/v1/customer/route-quotes", json=route_request(), headers=headers)
    assert quote_response.status_code == 200
    quote = quote_response.get_json()["data"]

    body = order_request(quote["quote_token"])
    body["delivery_fee_ksh"] = 1
    response = client.post("/api/v1/customer/orders", json=body, headers=headers)
    assert response.status_code == 201
    order = response.get_json()["data"]["order"]
    assert order["customer_id"] == user["id"]
    assert order["driver_id"] is None
    assert order["trip_status"] == "requested"
    assert order["distance_miles"] == 2.5
    assert order["delivery_fee_ksh"] == 250
    assert order["fare_amount_cents"] == 25000

    repeated = client.post("/api/v1/customer/orders", json=body, headers=headers)
    assert repeated.status_code == 200
    assert repeated.get_json()["data"]["order"]["id"] == order["id"]


def test_quote_requires_distinct_valid_coordinates(client):
    access_token, _ = register_customer(client)
    headers = {"Authorization": f"Bearer {access_token}"}
    body = route_request()
    body["destination_latitude"] = body["pickup_latitude"]
    body["destination_longitude"] = body["pickup_longitude"]

    response = client.post("/api/v1/customer/route-quotes", json=body, headers=headers)
    assert response.status_code == 400
    assert response.get_json()["error"] == "validation_error"


def test_quote_signing_refuses_the_default_development_secret(client, monkeypatch):
    from flask import current_app
    access_token, _ = register_customer(client)
    with client.application.app_context():
        current_app.config["SECRET_KEY"] = "dev-secret-change-me"
    response = client.post(
        "/api/v1/customer/route-quotes",
        json=route_request(),
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert response.status_code == 503
    assert response.get_json()["error"] == "not_configured"


def test_google_route_quote_uses_road_meters_for_fractional_pricing(client, monkeypatch):
    from flask import current_app
    from app.services import delivery_service

    class DirectionsResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return json.dumps({
                "status": "OK",
                "routes": [{
                    "legs": [{
                        "distance": {"value": 4023},
                        "duration": {"value": 900},
                    }],
                    "overview_polyline": {"points": "route"},
                }],
            }).encode()

    monkeypatch.setattr(delivery_service, "urlopen", lambda *args, **kwargs: DirectionsResponse())
    with client.application.app_context():
        current_app.config["GOOGLE_MAPS_SERVER_API_KEY"] = "server-secret"
        quote = delivery_service.calculate_delivery_quote(-1.28, 36.81, -1.27, 36.82)
    assert quote["distance_meters"] == 4023
    assert quote["delivery_fee_ksh"] == 250
    assert quote["route_polyline"] == "route"


def test_driver_registration_cannot_create_customer_role_or_elevated_roles(client):
    response = client.post("/api/v1/auth/register", json={
        "email": "admin@example.com",
        "password": "securepass",
        "full_name": "Not An Admin",
        "role": "operations_admin",
    })
    assert response.status_code == 400


def test_parcel_enters_driver_queue_and_customer_tracking_follows_status(client, monkeypatch):
    from app.models.driver import Driver
    from app.routes import customer

    monkeypatch.setattr(customer, "calculate_delivery_quote", lambda *args: {
        "distance_meters": 3219,
        "distance_miles": "2.0000",
        "rate_per_mile_ksh": "100",
        "delivery_fee_ksh": 200,
        "duration_seconds": 720,
        "route_polyline": "encoded-route",
    })
    customer_token, _ = register_customer(client)
    customer_headers = {"Authorization": f"Bearer {customer_token}"}
    quote_response = client.post("/api/v1/customer/route-quotes", json=route_request(), headers=customer_headers)
    quote_token = quote_response.get_json()["data"]["quote_token"]
    create_response = client.post(
        "/api/v1/customer/orders",
        json=order_request(quote_token),
        headers=customer_headers,
    )
    order = create_response.get_json()["data"]["order"]

    driver_response = client.post("/api/v1/auth/register", json={
        "email": "driver@example.com",
        "password": "securepass",
        "full_name": "Diana Driver",
        "role": "driver",
    })
    driver_token = driver_response.get_json()["data"]["access_token"]
    with client.application.app_context():
        driver = Driver.query.one()
        driver.verification_status = "approved"
        driver.availability_status = "online"
        db.session.commit()
    driver_headers = {"Authorization": f"Bearer {driver_token}"}

    queue = client.get("/api/v1/trips/available", headers=driver_headers)
    assert queue.status_code == 200
    assert [item["id"] for item in queue.get_json()["data"]["items"]] == [order["id"]]

    accepted = client.post(f"/api/v1/trips/{order['id']}/accept", headers=driver_headers)
    assert accepted.status_code == 200
    assert accepted.get_json()["data"]["trip"]["trip_status"] == "accepted"
    assert client.post(f"/api/v1/trips/{order['id']}/accept", headers=driver_headers).status_code == 409

    updated = client.patch(
        f"/api/v1/trips/{order['id']}/status",
        json={"trip_status": "arrived"},
        headers=driver_headers,
    )
    assert updated.status_code == 200
    tracked = client.get(
        f"/api/v1/customer/track/{order['order_reference']}",
        headers=customer_headers,
    )
    assert tracked.status_code == 200
    assert tracked.get_json()["data"]["order"]["trip_status"] == "arrived"
    assert tracked.get_json()["data"]["driver"]["full_name"] == "Diana Driver"
