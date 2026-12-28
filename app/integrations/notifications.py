import os


def is_configured():
    return all([
        os.environ.get("FCM_PROJECT_ID"),
        os.environ.get("FCM_CLIENT_EMAIL"),
        os.environ.get("FCM_PRIVATE_KEY"),
    ])


def config_status():
    return {
        "configured": is_configured(),
        "project_id": os.environ.get("FCM_PROJECT_ID", ""),
    }
