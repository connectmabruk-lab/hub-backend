from run import app


def test_maps_config_exposes_only_the_browser_key(monkeypatch):
    monkeypatch.setitem(app.config, "GOOGLE_MAPS_BROWSER_API_KEY", "browser-key")
    monkeypatch.setitem(app.config, "GOOGLE_MAPS_SERVER_API_KEY", "server-only-key")

    with app.test_client() as client:
        response = client.get("/api/v1/maps/config")

    assert response.status_code == 200
    data = response.get_json()
    assert data["google_maps_enabled"] is True
    assert data["google_maps_browser_api_key"] == "browser-key"
    assert "server-only-key" not in response.get_data(as_text=True)


def test_maps_config_never_uses_server_key_as_browser_key(monkeypatch):
    monkeypatch.setitem(app.config, "GOOGLE_MAPS_BROWSER_API_KEY", "")
    monkeypatch.setitem(app.config, "GOOGLE_MAPS_SERVER_API_KEY", "server-only-key")

    with app.test_client() as client:
        response = client.get("/api/v1/maps/config")

    assert response.status_code == 200
    data = response.get_json()
    assert data["google_maps_enabled"] is False
    assert data["google_maps_browser_api_key"] == ""
    assert "server-only-key" not in response.get_data(as_text=True)
