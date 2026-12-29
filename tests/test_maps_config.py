from run import app


def test_maps_config_reports_server_configuration_without_exposing_key(monkeypatch):
    monkeypatch.setitem(app.config, "GOOGLE_MAPS_API_KEY", "server-only-key")

    with app.test_client() as client:
        response = client.get("/api/v1/maps/config")

    assert response.status_code == 200
    data = response.get_json()
    assert data == {
        "google_maps_enabled": True,
        "offline_svg_available": True,
    }
    assert "server-only-key" not in response.get_data(as_text=True)
    assert "google_maps_browser_api_key" not in data


def test_maps_config_reports_unconfigured_when_no_server_key_exists(monkeypatch):
    monkeypatch.setitem(app.config, "GOOGLE_MAPS_API_KEY", "")

    with app.test_client() as client:
        response = client.get("/api/v1/maps/config")

    assert response.status_code == 200
    assert response.get_json()["google_maps_enabled"] is False
    assert "google_maps_browser_api_key" not in response.get_json()


def test_integration_status_reports_only_server_key_presence(monkeypatch):
    monkeypatch.setitem(app.config, "GOOGLE_MAPS_API_KEY", "server-only-key")

    with app.test_client() as client:
        response = client.get("/api/v1/integrations/status")

    assert response.status_code == 200
    assert response.get_json()["google_maps"] == {"configured": True}
    assert "server-only-key" not in response.get_data(as_text=True)
