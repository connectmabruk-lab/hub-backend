import os


def is_configured():
    return bool(os.environ.get("GOOGLE_MAPS_API_KEY"))


def config_status():
    return {
        "configured": is_configured(),
        "has_server_key": is_configured(),
    }
