import os


def is_configured():
    return bool(os.environ.get("GOOGLE_MAPS_SERVER_API_KEY"))


def config_status():
    return {
        "configured": is_configured(),
        "has_browser_key": bool(os.environ.get("GOOGLE_MAPS_API_KEY")),
        "has_server_key": bool(os.environ.get("GOOGLE_MAPS_SERVER_API_KEY")),
        "map_id": os.environ.get("GOOGLE_MAPS_MAP_ID", ""),
    }
