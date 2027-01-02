import pytest
from run import app

@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c

def test_health(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"

def test_register_and_login(client):
    r = client.post("/api/v1/auth/register", json={
        "email": "test@example.com", "password": "password123", "full_name": "Test Driver"
    })
    assert r.status_code == 201
    data = r.get_json()["data"]
    assert "access_token" in data
    r2 = client.post("/api/v1/auth/login", json={
        "email": "test@example.com", "password": "password123"
    })
    assert r2.status_code == 200

def test_vehicle_catalog_has_all_supported_categories(client):
    r = client.get("/api/v1/vehicles")
    assert r.status_code == 200
    vehicles = r.get_json()["data"]["items"]
    assert {vehicle["vehicle_type"] for vehicle in vehicles} == {"truck", "van", "motorbike", "bicycle"}
    assert all(vehicle["cargo_capacity_kg"] > 0 for vehicle in vehicles)

def test_integrations_status(client):
    r = client.get("/api/v1/integrations/status")
    assert r.status_code == 200
    j = r.get_json()
    assert "google_maps" in j

def test_forgot_password_reports_unconfigured_recovery(client):
    r = client.post("/api/v1/auth/forgot-password", json={"email": "driver@example.com"})
    assert r.status_code == 503
    assert r.get_json()["error"] == "not_configured"