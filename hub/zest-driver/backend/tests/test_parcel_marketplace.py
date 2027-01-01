import pytest
from flask_jwt_extended import create_access_token

from app import create_app
from app.extensions import db
from app.models.driver import Driver
from app.models.user import User
from app.routes import maps as maps_routes
from config import Config


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite://"


@pytest.fixture
def marketplace(monkeypatch):
    app = create_app(TestConfig)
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


def _create_order(client, token, proposed_price=400, key="request-key-0001", weight_kg=1.25):
    quote_response = client.post(
        "/api/v1/customer/route-quotes",
        json={"pickup_place_id": "pickup", "destination_place_id": "destination"},
        headers=_headers(token),
    )
    assert quote_response.status_code == 200
    quote = quote_response.get_json()["data"]
    response = client.post(
        "/api/v1/customer/orders",
        json=_order_data(quote, proposed_price, key, weight_kg),
        headers=_headers(token),
    )
    return response, quote


def _order_data(quote, proposed_price, key, weight_kg=1.25):
    return {
        "pickup_place_id": "pickup",
        "destination_place_id": "destination",
        "quote_token": quote["quote_token"],
        "idempotency_key": key,
        "parcel_category": "small_package",
        "parcel_weight_kg": weight_kg,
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


def test_customer_must_confirm_before_driver_assignment(marketplace):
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

    confirmed = client.post(
        f"/api/v1/customer/orders/{order_id}/confirm-driver",
        json={"negotiation_id": negotiation_id},
        headers=_headers(tokens["customer"]),
    )
    assert confirmed.status_code == 200
    assigned_order = confirmed.get_json()["data"]["order"]
    assert assigned_order["trip_status"] == "driver_assigned"
    assert assigned_order["driver_id"] is not None
    assert assigned_order["confirmed_at"] is not None

    duplicate_confirmation = client.post(
        f"/api/v1/customer/orders/{order_id}/confirm-driver",
        json={"negotiation_id": negotiation_id},
        headers=_headers(tokens["customer"]),
    )
    assert duplicate_confirmation.status_code == 409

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


def test_competing_driver_offers_require_one_explicit_assignment(marketplace):
    client, tokens = marketplace
    order_response, _ = _create_order(
        client,
        tokens["customer"],
        key="two-drivers-request",
    )
    order_id = order_response.get_json()["data"]["order"]["id"]
    first_offer = client.post(
        f"/api/v1/driver/trips/{order_id}/negotiate",
        json={"amount_ksh": 410},
        headers=_headers(tokens["approved"]),
    )
    second_offer = client.post(
        f"/api/v1/driver/trips/{order_id}/negotiate",
        json={"amount_ksh": 420},
        headers=_headers(tokens["second_approved"]),
    )
    assert first_offer.status_code == 201
    assert second_offer.status_code == 201

    first_negotiation_id = first_offer.get_json()["data"]["negotiation_id"]
    second_negotiation_id = second_offer.get_json()["data"]["negotiation_id"]
    accepted = client.post(
        f"/api/v1/customer/orders/{order_id}/negotiations",
        json={"action": "accept", "negotiation_id": second_negotiation_id},
        headers=_headers(tokens["customer"]),
    )
    assert accepted.status_code == 200

    confirmation = client.post(
        f"/api/v1/customer/orders/{order_id}/confirm-driver",
        json={"negotiation_id": second_negotiation_id},
        headers=_headers(tokens["customer"]),
    )
    assert confirmation.status_code == 200
    assert confirmation.get_json()["data"]["order"]["driver_id"] == tokens["second_approved_driver_id"]

    competing_confirmation = client.post(
        f"/api/v1/customer/orders/{order_id}/confirm-driver",
        json={"negotiation_id": first_negotiation_id},
        headers=_headers(tokens["customer"]),
    )
    assert competing_confirmation.status_code == 409


def test_driver_accepting_the_customer_price_still_requires_customer_confirmation(marketplace):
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

    confirmed = client.post(
        f"/api/v1/customer/orders/{order_id}/confirm-driver",
        json={"negotiation_id": data["negotiation_id"]},
        headers=_headers(tokens["customer"]),
    )
    assert confirmed.status_code == 200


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
