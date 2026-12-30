from io import BytesIO

import pytest
from flask_jwt_extended import create_access_token

from app import create_app
from app.extensions import db
from app.models.driver import Driver
from app.models.user import User
from config import Config


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret"
    JWT_SECRET_KEY = "test-jwt-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    RATELIMIT_ENABLED = False


@pytest.fixture
def client(tmp_path):
    app = create_app(TestConfig)
    app.instance_path = str(tmp_path)
    with app.app_context():
        db.create_all()
        driver_user = User(
            email="driver@example.com",
            password_hash="unused",
            role="driver",
            full_name="Test Driver",
            account_status="active",
        )
        customer = User(
            email="customer@example.com",
            password_hash="unused",
            role="customer",
            full_name="Test Customer",
            account_status="active",
        )
        admin = User(
            email="admin@example.com",
            password_hash="unused",
            role="operations_admin",
            full_name="Test Admin",
            account_status="active",
        )
        db.session.add_all((driver_user, customer, admin))
        db.session.flush()
        driver = Driver(
            user_id=driver_user.id,
            full_name=driver_user.full_name,
            verification_status="pending",
        )
        db.session.add(driver)
        db.session.commit()
        tokens = {
            "driver": create_access_token(identity=str(driver_user.id)),
            "customer": create_access_token(identity=str(customer.id)),
            "admin": create_access_token(identity=str(admin.id)),
            "driver_id": driver.id,
        }
        with app.test_client() as test_client:
            yield test_client, tokens
        db.session.remove()
        db.drop_all()


def test_driver_can_upload_private_documents_and_submit_verification(client):
    test_client, tokens = client
    headers = {"Authorization": f"Bearer {tokens['driver']}"}
    png = b"\x89PNG\r\n\x1a\nprivate document"

    for kind in ("passport_photo", "licence_front", "vehicle_photo"):
        response = test_client.post(
            "/api/v1/uploads/driver-document",
            data={"kind": kind, "file": (BytesIO(png), f"{kind}.png")},
            headers=headers,
            content_type="multipart/form-data",
        )
        assert response.status_code == 201
        assert response.get_json()["data"]["kind"] == kind

    response = test_client.post(
        "/api/v1/driver/registration",
        json={
            "full_name": "Test Driver",
            "phone_number": "+254712345678",
            "age": 25,
            "vehicle_plate": "KDA 123A",
            "vehicle_category": "Motorcycle",
            "consent": True,
            "passport_photo_path": "/etc/passwd",
        },
        headers=headers,
    )
    assert response.status_code == 201
    driver = response.get_json()["data"]["driver"]
    assert driver["verification_status"] == "pending_verification"
    assert driver["vehicle_plate"] == "KDA 123A"
    assert driver["documents_submitted"] == {
        "passport_photo": True,
        "licence_front": True,
        "licence_back": False,
        "vehicle_photo": True,
    }
    assert "passport_photo_path" not in driver

    status = test_client.get("/api/v1/driver/verification", headers=headers)
    assert status.status_code == 200
    assert status.get_json()["data"]["submitted"] is True
    assert status.get_json()["data"]["can_accept_orders"] is False


def test_driver_documents_are_private_to_owner_and_admin(client):
    test_client, tokens = client
    upload = test_client.post(
        "/api/v1/uploads/driver-document",
        data={
            "kind": "passport_photo",
            "file": (BytesIO(b"\x89PNG\r\n\x1a\nprivate"), "passport.png"),
        },
        headers={"Authorization": f"Bearer {tokens['driver']}"},
        content_type="multipart/form-data",
    )
    assert upload.status_code == 201
    url = f"/api/v1/uploads/driver-document/{tokens['driver_id']}/passport_photo"

    owner_response = test_client.get(
        url, headers={"Authorization": f"Bearer {tokens['driver']}"}
    )
    assert owner_response.status_code == 200
    assert owner_response.headers["Cache-Control"] == "private, no-store"

    customer_response = test_client.get(
        url, headers={"Authorization": f"Bearer {tokens['customer']}"}
    )
    assert customer_response.status_code == 403

    admin_response = test_client.get(
        url, headers={"Authorization": f"Bearer {tokens['admin']}"}
    )
    assert admin_response.status_code == 200


def test_registration_requires_uploaded_documents_and_valid_age(client):
    test_client, tokens = client
    headers = {"Authorization": f"Bearer {tokens['driver']}"}
    payload = {
        "full_name": "Test Driver",
        "phone_number": "+254712345678",
        "age": 17,
        "vehicle_plate": "KDA 123A",
        "consent": True,
    }
    response = test_client.post("/api/v1/driver/registration", json=payload, headers=headers)
    assert response.status_code == 400
    assert "18 years" in response.get_json()["message"]

    payload["age"] = 25
    response = test_client.post("/api/v1/driver/registration", json=payload, headers=headers)
    assert response.status_code == 400
    assert "Upload" in response.get_json()["message"]
