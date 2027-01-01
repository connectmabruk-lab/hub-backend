from io import BytesIO

import pytest
from flask_jwt_extended import create_access_token
from werkzeug.security import generate_password_hash

from app import create_app
from app.extensions import db
from app.models.audit_log import AuditLog
from app.models.driver import Driver
from app.models.notification import Notification
from app.models.user import User
from app.routes import maps as maps_routes
from config import Config


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"


@pytest.fixture
def marketplace(monkeypatch, tmp_path):
    app = create_app(TestConfig)
    app.config["PRIVATE_DOCUMENTS_DIR"] = str(tmp_path / "private-documents")
    with app.app_context():
        db.create_all()
        customer = User(email="parcel-customer@example.test", password_hash="unused", role="customer")
        approved_user = User(email="approved-driver@example.test", password_hash="unused", role="driver")
        second_approved_user = User(email="second-approved-driver@example.test", password_hash="unused", role="driver")
        pending_user = User(email="pending-driver@example.test", password_hash="unused", role="driver")
        admin = User(email="admin@example.test", password_hash="unused", role="operations_admin")
        db.session.add_all((customer, approved_user, second_approved_user, pending_user, admin))
        db.session.flush()
        approved_driver = Driver(
            user_id=approved_user.id,
            full_name="Approved Driver",
            vehicle_category="motorbike",
            verification_status="approved",
            availability_status="online",
        )
        second_approved_driver = Driver(
            user_id=second_approved_user.id,
            full_name="Second Approved Driver",
            vehicle_category="van",
            verification_status="approved",
            availability_status="online",
        )
        pending_driver = Driver(
            user_id=pending_user.id,
            full_name="Pending Driver",
            vehicle_category="motorbike",
            verification_status="pending_verification",
        )
        db.session.add_all((approved_driver, second_approved_driver, pending_driver))
        db.session.commit()
        tokens = {
            "customer": create_access_token(identity=str(customer.id)),
            "approved": create_access_token(identity=str(approved_user.id)),
            "second_approved": create_access_token(identity=str(second_approved_user.id)),
            "pending": create_access_token(identity=str(pending_user.id)),
            "admin": create_access_token(identity=str(admin.id)),
            "approved_driver_id": approved_driver.id,
            "second_approved_driver_id": second_approved_driver.id,
        }
        monkeypatch.setattr(
            maps_routes,
            "place_details",
            lambda place_id: {
                "place_id": place_id,
                "display_name": f"{place_id} location",
                "address": f"{place_id} address",
                "latitude": -1.28 if place_id == "pickup" else -1.30,
                "longitude": 36.81 if place_id == "pickup" else 36.83,
            },
        )
        monkeypatch.setattr(
            maps_routes,
            "calculate_driving_route",
            lambda _pickup, _destination: {
                "distance_meters": 5000,
                "duration_seconds": 900,
                "route_polyline": "verified-route",
            },
        )
        with app.test_client() as client:
            yield client, tokens
        db.session.remove()
        db.drop_all()


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _create_order(
    client,
    token,
    proposed_price=400,
    key="request-key-0001",
    weight_kg=1.25,
    required_vehicle_category=None,
):
    quote_response = client.post(
        "/api/v1/customer/route-quotes",
        json={"pickup_place_id": "pickup", "destination_place_id": "destination"},
        headers=_headers(token),
    )
    assert quote_response.status_code == 200
    quote = quote_response.get_json()["data"]
    response = client.post(
        "/api/v1/customer/orders",
        json=_order_data(quote, proposed_price, key, weight_kg, required_vehicle_category),
        headers=_headers(token),
    )
    return response, quote


def _order_data(quote, proposed_price, key, weight_kg=1.25, required_vehicle_category=None):
    return {
        "pickup_place_id": "pickup",
        "destination_place_id": "destination",
        "quote_token": quote["quote_token"],
        "idempotency_key": key,
        "parcel_category": "small_package",
        "parcel_weight_kg": weight_kg,
        "required_vehicle_category": required_vehicle_category,
        "is_fragile": False,
        "sender_name": "Sender",
        "sender_phone": "0712345678",
        "recipient_name": "Recipient",
        "recipient_phone": "0723456789",
        "delivery_instructions": "Call on arrival",
        "proposed_price_ksh": proposed_price,
    }


def test_route_quote_bounds_and_order_idempotency(marketplace):
    client, tokens = marketplace
    response, quote = _create_order(client, tokens["customer"])

    assert response.status_code == 201
    order = response.get_json()["data"]["order"]
    assert quote["minimum_delivery_fee_ksh"] == 360
    assert quote["maximum_delivery_fee_ksh"] == 440
    assert order["delivery_fee_ksh"] == 400

    duplicate = client.post(
        "/api/v1/customer/orders",
        json=_order_data(quote, 400, "request-key-0001"),
        headers=_headers(tokens["customer"]),
    )
    assert duplicate.status_code == 200
    assert duplicate.get_json()["data"]["order"]["id"] == order["id"]
    reused_quote = client.post(
        "/api/v1/customer/orders",
        json=_order_data(quote, 400, "different-request-key"),
        headers=_headers(tokens["customer"]),
    )
    assert reused_quote.status_code == 409


@pytest.mark.parametrize("proposed_price", [359, 441])
def test_customer_offer_must_stay_inside_quote_range(marketplace, proposed_price):
    client, tokens = marketplace
    response, quote = _create_order(
        client,
        tokens["customer"],
        proposed_price=proposed_price,
        key=f"out-of-range-{proposed_price}",
    )

    assert quote["minimum_delivery_fee_ksh"] == 360
    assert quote["maximum_delivery_fee_ksh"] == 440
    assert response.status_code == 400
    assert response.get_json()["error"] == "price_out_of_range"


def test_driver_browsing_is_private_and_offers_are_bounded(marketplace):
    client, tokens = marketplace
    order_response, _ = _create_order(client, tokens["customer"])
    assert order_response.status_code == 201
    order_id = order_response.get_json()["data"]["order"]["id"]

    available = client.get("/api/v1/trips/available", headers=_headers(tokens["pending"]))
    assert available.status_code == 200
    item = available.get_json()["data"]["items"][0]
    assert item["recipient_phone"] is None
    assert item["sender_phone"] is None
    assert item["delivery_instructions"] is None

    denied = client.post(
        f"/api/v1/driver/trips/{order_id}/negotiate",
        json={"amount_ksh": 400},
        headers=_headers(tokens["pending"]),
    )
    assert denied.status_code == 403

    outside_bounds = client.post(
        f"/api/v1/driver/trips/{order_id}/negotiate",
        json={"amount_ksh": 441},
        headers=_headers(tokens["approved"]),
    )
    assert outside_bounds.status_code == 400
    assert outside_bounds.get_json()["error"] == "price_out_of_range"


def test_agreed_delivery_is_published_then_claimed_by_first_eligible_driver(marketplace):
    client, tokens = marketplace
    order_response, _ = _create_order(client, tokens["customer"])
    order_id = order_response.get_json()["data"]["order"]["id"]
    offer_response = client.post(
        f"/api/v1/driver/trips/{order_id}/negotiate",
        json={"amount_ksh": 420},
        headers=_headers(tokens["approved"]),
    )
    assert offer_response.status_code == 201
    negotiation_id = offer_response.get_json()["data"]["negotiation_id"]

    accepted = client.post(
        f"/api/v1/customer/orders/{order_id}/negotiations",
        json={"action": "accept"},
        headers=_headers(tokens["customer"]),
    )
    assert accepted.status_code == 200
    accepted_order = accepted.get_json()["data"]["order"]
    assert accepted_order["trip_status"] == "requested"
    assert accepted_order["driver_id"] is None

    legacy_confirmation = client.post(
        f"/api/v1/customer/orders/{order_id}/confirm-driver",
        json={"negotiation_id": negotiation_id},
        headers=_headers(tokens["customer"]),
    )
    assert legacy_confirmation.status_code == 409
    assert legacy_confirmation.get_json()["error"] == "delivery_quest_required"

    published = client.post(
        f"/api/v1/customer/orders/{order_id}/publish",
        json={"negotiation_id": negotiation_id},
        headers=_headers(tokens["customer"]),
    )
    assert published.status_code == 200
    published_order = published.get_json()["data"]["order"]
    assert published_order["trip_status"] == "available"
    assert published_order["driver_id"] is None

    quests = client.get("/api/v1/driver/delivery-quests", headers=_headers(tokens["approved"]))
    assert quests.status_code == 200
    quest = quests.get_json()["data"]["items"][0]
    assert quest["sender_phone"] is None
    assert quest["recipient_phone"] is None
    assert quest["delivery_instructions"] is None

    claimed = client.post(
        f"/api/v1/driver/delivery-quests/{order_id}/accept",
        headers=_headers(tokens["approved"]),
    )
    assert claimed.status_code == 200
    assigned_order = claimed.get_json()["data"]["trip"]
    assert assigned_order["trip_status"] == "driver_assigned"
    assert assigned_order["driver_id"] == tokens["approved_driver_id"]
    assert assigned_order["confirmed_at"] is not None

    competing_claim = client.post(
        f"/api/v1/driver/delivery-quests/{order_id}/accept",
        headers=_headers(tokens["second_approved"]),
    )
    assert competing_claim.status_code == 409

    forbidden_accept = client.post(
        f"/api/v1/trips/{order_id}/accept",
        headers=_headers(tokens["approved"]),
    )
    assert forbidden_accept.status_code == 409

    invalid_transition = client.patch(
        f"/api/v1/trips/{order_id}/status",
        json={"trip_status": "in_transit"},
        headers=_headers(tokens["approved"]),
    )
    assert invalid_transition.status_code == 409
    for next_status in ("pickup_in_progress", "picked_up", "in_transit", "delivered"):
        response = client.patch(
            f"/api/v1/trips/{order_id}/status",
            json={"trip_status": next_status},
            headers=_headers(tokens["approved"]),
        )
        assert response.status_code == 200


def test_delivery_quest_matching_and_first_claim(marketplace):
    client, tokens = marketplace
    order_response, _ = _create_order(
        client,
        tokens["customer"],
        key="heavy-van-quest",
        weight_kg=31,
    )
    order_id = order_response.get_json()["data"]["order"]["id"]
    offer = client.post(
        f"/api/v1/driver/trips/{order_id}/negotiate",
        json={"amount_ksh": 410},
        headers=_headers(tokens["second_approved"]),
    )
    assert offer.status_code == 201
    negotiation_id = offer.get_json()["data"]["negotiation_id"]
    accepted = client.post(
        f"/api/v1/customer/orders/{order_id}/negotiations",
        json={"action": "accept", "negotiation_id": negotiation_id},
        headers=_headers(tokens["customer"]),
    )
    assert accepted.status_code == 200
    published = client.post(
        f"/api/v1/customer/orders/{order_id}/publish",
        json={"negotiation_id": negotiation_id},
        headers=_headers(tokens["customer"]),
    )
    assert published.status_code == 200

    motorbike_quests = client.get(
        "/api/v1/driver/delivery-quests",
        headers=_headers(tokens["approved"]),
    )
    van_quests = client.get(
        "/api/v1/driver/delivery-quests",
        headers=_headers(tokens["second_approved"]),
    )
    assert motorbike_quests.status_code == 200
    assert all(item["id"] != order_id for item in motorbike_quests.get_json()["data"]["items"])
    assert any(item["id"] == order_id for item in van_quests.get_json()["data"]["items"])

    claim = client.post(
        f"/api/v1/driver/delivery-quests/{order_id}/accept",
        headers=_headers(tokens["second_approved"]),
    )
    competing_claim = client.post(
        f"/api/v1/driver/delivery-quests/{order_id}/accept",
        headers=_headers(tokens["approved"]),
    )
    assert claim.status_code == 200
    assert claim.get_json()["data"]["trip"]["driver_id"] == tokens["second_approved_driver_id"]
    assert competing_claim.status_code == 409


def test_delivery_quest_requires_the_exact_requested_vehicle(marketplace):
    client, tokens = marketplace
    order_response, _ = _create_order(
        client,
        tokens["customer"],
        key="motorbike-only-quest",
        weight_kg=10,
        required_vehicle_category="motorbike",
    )
    order_id = order_response.get_json()["data"]["order"]["id"]
    accepted = client.post(
        f"/api/v1/driver/trips/{order_id}/accept-offer",
        headers=_headers(tokens["approved"]),
    )
    assert accepted.status_code == 201
    negotiation_id = accepted.get_json()["data"]["negotiation_id"]
    published = client.post(
        f"/api/v1/customer/orders/{order_id}/publish",
        json={"negotiation_id": negotiation_id},
        headers=_headers(tokens["customer"]),
    )
    assert published.status_code == 200

    motorbike_quests = client.get(
        "/api/v1/driver/delivery-quests",
        headers=_headers(tokens["approved"]),
    )
    van_quests = client.get(
        "/api/v1/driver/delivery-quests",
        headers=_headers(tokens["second_approved"]),
    )
    assert any(item["id"] == order_id for item in motorbike_quests.get_json()["data"]["items"])
    assert all(item["id"] != order_id for item in van_quests.get_json()["data"]["items"])


def test_driver_accepting_customer_price_still_requires_customer_publication(marketplace):
    client, tokens = marketplace
    order_response, _ = _create_order(client, tokens["customer"])
    order_id = order_response.get_json()["data"]["order"]["id"]
    accepted = client.post(
        f"/api/v1/driver/trips/{order_id}/accept-offer",
        headers=_headers(tokens["approved"]),
    )
    assert accepted.status_code == 201
    data = accepted.get_json()["data"]
    assert data["negotiation"]["status"] == "agreed"

    before_confirmation = client.get(
        f"/api/v1/customer/orders/{order_id}",
        headers=_headers(tokens["customer"]),
    ).get_json()["data"]["order"]
    assert before_confirmation["driver_id"] is None
    assert before_confirmation["trip_status"] == "requested"

    published = client.post(
        f"/api/v1/customer/orders/{order_id}/publish",
        json={"negotiation_id": data["negotiation_id"]},
        headers=_headers(tokens["customer"]),
    )
    assert published.status_code == 200
    assert published.get_json()["data"]["order"]["trip_status"] == "available"

    accepted_quest = client.post(
        f"/api/v1/driver/delivery-quests/{order_id}/accept",
        headers=_headers(tokens["approved"]),
    )
    assert accepted_quest.status_code == 200
    assert accepted_quest.get_json()["data"]["trip"]["trip_status"] == "driver_assigned"


def test_notifications_are_persistent_and_read_is_owner_scoped(marketplace):
    client, tokens = marketplace
    order_response, _ = _create_order(client, tokens["customer"], key="notification-request")
    assert order_response.status_code == 201

    listed = client.get("/api/v1/notifications", headers=_headers(tokens["customer"]))
    assert listed.status_code == 200
    payload = listed.get_json()["data"]
    notification = next(
        item for item in payload["items"]
        if item["event_type"] == "parcel.request_submitted"
    )
    assert payload["unread_count"] >= 1

    forbidden = client.post(
        f"/api/v1/notifications/{notification['id']}/read",
        headers=_headers(tokens["approved"]),
    )
    assert forbidden.status_code == 404
    marked = client.post(
        f"/api/v1/notifications/{notification['id']}/read",
        headers=_headers(tokens["customer"]),
    )
    assert marked.status_code == 200
    assert marked.get_json()["data"]["notification"]["read_at"] is not None


def test_admin_login_audits_and_document_review_uses_private_uploads(marketplace, tmp_path):
    client, _ = marketplace
    with client.application.app_context():
        admin = User.query.filter_by(email="admin@example.test").one()
        admin.password_hash = generate_password_hash("StrongTestPassword1!")
        db.session.commit()

    denied_login = client.post(
        "/api/v1/auth/admin/login",
        json={"email": "admin@example.test", "password": "incorrect"},
    )
    assert denied_login.status_code == 401
    login = client.post(
        "/api/v1/auth/admin/login",
        json={"email": "admin@example.test", "password": "StrongTestPassword1!"},
    )
    assert login.status_code == 200
    admin_token = login.get_json()["data"]["access_token"]
    assert client.get("/api/v1/admin/overview", headers=_headers(admin_token)).status_code == 200

    registered = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new-driver@example.test",
            "password": "DriverPassword1!",
            "full_name": "New Driver",
            "role": "driver",
        },
    )
    assert registered.status_code == 201
    driver_token = registered.get_json()["data"]["access_token"]
    driver_id = registered.get_json()["data"]["driver"]["id"]
    document_kinds = ("passport_photo", "licence_front", "vehicle_photo")
    registration = {
        "full_name": "New Driver",
        "phone_number": "0712345678",
        "age": 25,
        "vehicle_plate": "KAA123A",
        "vehicle_category": "motorbike",
        "consent": True,
        "passport_photo_path": str(tmp_path / "forged-passport.png"),
        "licence_front_path": str(tmp_path / "forged-licence.png"),
        "vehicle_photo_path": str(tmp_path / "forged-vehicle.png"),
    }

    missing_uploads = client.post(
        "/api/v1/driver/registration",
        json=registration,
        headers=_headers(driver_token),
    )
    assert missing_uploads.status_code == 400

    def upload_documents():
        for kind in document_kinds:
            response = client.post(
                "/api/v1/uploads/driver-document",
                data={"kind": kind, "file": (BytesIO(b"test-image-bytes"), f"{kind}.png")},
                content_type="multipart/form-data",
                headers=_headers(driver_token),
            )
            assert response.status_code == 201
            assert "path" not in str(response.get_json()["data"]).lower()

    upload_documents()
    submitted = client.post(
        "/api/v1/driver/registration",
        json=registration,
        headers=_headers(driver_token),
    )
    assert submitted.status_code == 201
    assert submitted.get_json()["data"]["driver"]["verification_status"] == "pending_verification"

    with client.application.app_context():
        driver = db.session.get(Driver, driver_id)
        original_path = driver.passport_photo_path
        driver.passport_photo_path = str(tmp_path / "outside-document.png")
        outside_file = tmp_path / "outside-document.png"
        outside_file.write_bytes(b"not a private driver document")
        db.session.commit()

    rejected_path = client.get(
        f"/api/v1/uploads/driver-document/{driver_id}/passport_photo",
        headers=_headers(admin_token),
    )
    assert rejected_path.status_code == 404
    invalid_approval = client.post(
        f"/api/v1/admin/drivers/{driver_id}/approve",
        headers=_headers(admin_token),
    )
    assert invalid_approval.status_code == 409

    with client.application.app_context():
        driver = db.session.get(Driver, driver_id)
        driver.passport_photo_path = original_path
        db.session.commit()

    rejected = client.post(
        f"/api/v1/admin/drivers/{driver_id}/reject",
        json={"reason": "Please upload a clearer licence image."},
        headers=_headers(admin_token),
    )
    assert rejected.status_code == 200
    assert rejected.get_json()["data"]["driver"]["verification_rejection_reason"] == (
        "Please upload a clearer licence image."
    )
    upload_documents()
    resubmitted = client.post(
        "/api/v1/driver/registration",
        json=registration,
        headers=_headers(driver_token),
    )
    assert resubmitted.status_code == 201

    approved = client.post(
        f"/api/v1/admin/drivers/{driver_id}/approve",
        headers=_headers(admin_token),
    )
    assert approved.status_code == 200
    assert approved.get_json()["data"]["driver"]["verification_status"] == "approved"

    with client.application.app_context():
        actions = {entry.action for entry in AuditLog.query.all()}
        assert "admin_login_failed" in actions
        assert "admin_login_succeeded" in actions
        assert Notification.query.filter_by(
            user_id=registered.get_json()["data"]["user"]["id"],
            event_type="driver.document_rejected",
        ).count() == 1
        assert Notification.query.filter_by(
            user_id=registered.get_json()["data"]["user"]["id"],
            event_type="driver.document_approved",
        ).count() == 1


def test_vehicle_weight_capacity_is_checked_before_offer_and_assignment(marketplace):
    client, tokens = marketplace
    order_response, _ = _create_order(
        client,
        tokens["customer"],
        key="heavy-motorbike-parcel",
        weight_kg=31,
    )
    order_id = order_response.get_json()["data"]["order"]["id"]
    available = client.get("/api/v1/trips/available", headers=_headers(tokens["approved"]))
    assert all(item["id"] != order_id for item in available.get_json()["data"]["items"])

    offer = client.post(
        f"/api/v1/driver/trips/{order_id}/negotiate",
        json={"amount_ksh": 400},
        headers=_headers(tokens["approved"]),
    )
    assert offer.status_code == 409
    assert offer.get_json()["error"] == "vehicle_capacity"


def test_admin_parcel_monitoring_includes_negotiation_history(marketplace):
    client, tokens = marketplace
    order_response, _ = _create_order(client, tokens["customer"])
    order_id = order_response.get_json()["data"]["order"]["id"]
    client.post(
        f"/api/v1/driver/trips/{order_id}/negotiate",
        json={"amount_ksh": 420},
        headers=_headers(tokens["approved"]),
    )

    response = client.get("/api/v1/admin/parcels", headers=_headers(tokens["admin"]))
    assert response.status_code == 200
    parcel = response.get_json()["data"]["items"][0]
    assert parcel["order"]["id"] == order_id
    assert len(parcel["negotiations"]) == 2
    assert parcel["customer"]["full_name"] == "Sender"
