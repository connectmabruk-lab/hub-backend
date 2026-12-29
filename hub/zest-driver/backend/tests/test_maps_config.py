from run import app


def test_maps_config_reports_key_presence_without_exposing_key(monkeypatch):
    monkeypatch.setitem(app.config, "GOOGLE_MAPS_API_KEY", "server-only-key")

    with app.test_client() as client:
        response = client.get("/api/v1/maps/config")

    assert response.status_code == 200
    data = response.get_json()
    assert data["google_maps_enabled"] is True
    assert "google_maps_browser_api_key" not in data
    assert "server-only-key" not in response.get_data(as_text=True)
