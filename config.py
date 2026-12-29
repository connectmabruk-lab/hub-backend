import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


def _env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in ("1", "true", "yes", "on")


def _csv(name, default=""):
    val = os.environ.get(name, default)
    if not val:
        return []
    return [v.strip() for v in val.split(",") if v.strip()]


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or "dev-secret-change-me"
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY") or "dev-jwt-secret-change-me"
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(
        minutes=int(os.environ.get("ACCESS_TOKEN_EXPIRES_MINUTES", 30))
    )
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(
        days=int(os.environ.get("REFRESH_TOKEN_EXPIRES_DAYS", 30))
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = _env_bool("SQL_ECHO", False)
    JSON_SORT_KEYS = False

    # CORS
    FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")
    ALLOWED_ORIGINS = _csv("ALLOWED_ORIGINS", "http://localhost:5173")

    # Third-party credentials (kept server-side only)
    GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
    GOOGLE_MAPS_BROWSER_API_KEY = os.environ.get("GOOGLE_MAPS_BROWSER_API_KEY", "")
    GOOGLE_MAPS_SERVER_API_KEY = os.environ.get("GOOGLE_MAPS_SERVER_API_KEY") or GOOGLE_MAPS_API_KEY
    GOOGLE_MAPS_MAP_ID = os.environ.get("GOOGLE_MAPS_MAP_ID", "")
    GOOGLE_MAPS_ENABLED = bool(GOOGLE_MAPS_BROWSER_API_KEY or GOOGLE_MAPS_SERVER_API_KEY)

    CLOUDINARY_CLOUD_NAME = os.environ.get("CLOUDINARY_CLOUD_NAME", "")
    CLOUDINARY_API_KEY = os.environ.get("CLOUDINARY_API_KEY", "")
    CLOUDINARY_API_SECRET = os.environ.get("CLOUDINARY_API_SECRET", "")
    CLOUDINARY_SECURE = _env_bool("CLOUDINARY_SECURE", True)
    CLOUDINARY_ENABLED = bool(CLOUDINARY_CLOUD_NAME and CLOUDINARY_API_KEY and CLOUDINARY_API_SECRET)

    FCM_PROJECT_ID = os.environ.get("FCM_PROJECT_ID", "")
    FCM_CLIENT_EMAIL = os.environ.get("FCM_CLIENT_EMAIL", "")
    FCM_PRIVATE_KEY = os.environ.get("FCM_PRIVATE_KEY", "")
    FCM_ENABLED = bool(FCM_PROJECT_ID and FCM_CLIENT_EMAIL and FCM_PRIVATE_KEY)

    RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
    MAIL_FROM = os.environ.get("MAIL_FROM", "noreply@zestdriver.local")
    EMAIL_ENABLED = bool(RESEND_API_KEY)

    PAYMENT_PROVIDER = os.environ.get("PAYMENT_PROVIDER", "")
    PAYMENT_API_KEY = os.environ.get("PAYMENT_API_KEY", "")
    PAYMENT_API_SECRET = os.environ.get("PAYMENT_API_SECRET", "")
    PAYMENT_WEBHOOK_SECRET = os.environ.get("PAYMENT_WEBHOOK_SECRET", "")
    PAYMENT_ENABLED = bool(PAYMENT_PROVIDER and PAYMENT_API_KEY)

    APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://localhost:5173")
    BACKEND_BASE_URL = os.environ.get("BACKEND_BASE_URL", "http://localhost:5000")

    UPLOAD_MAX_SIZE_MB = int(os.environ.get("UPLOAD_MAX_SIZE_MB", 10))
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")

    DATABASE_URL = os.environ.get("DATABASE_URL") or "sqlite:///./zest_driver.db"
    SQLALCHEMY_DATABASE_URI = DATABASE_URL

    @classmethod
    def integration_status(cls):
        return {
            "google_maps": {
                "configured": cls.GOOGLE_MAPS_ENABLED,
                "has_browser_key": bool(cls.GOOGLE_MAPS_BROWSER_API_KEY),
                "has_server_key": bool(cls.GOOGLE_MAPS_SERVER_API_KEY),
            },
            "cloudinary": {"configured": cls.CLOUDINARY_ENABLED},
            "email": {"configured": cls.EMAIL_ENABLED},
            "push_notifications": {"configured": cls.FCM_ENABLED},
            "payment_provider": {"configured": cls.PAYMENT_ENABLED},
        }
