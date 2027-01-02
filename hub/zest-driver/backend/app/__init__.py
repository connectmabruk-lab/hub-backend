from flask import Flask
import logging
import os

from config import Config
from app.extensions import db, migrate, jwt, cors, bcrypt, limiter, compress


def create_app(config_object=Config):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object)
    _validate_production_config(app)

    # Logging
    logging.basicConfig(
        level=getattr(logging, app.config.get("LOG_LEVEL", "INFO"), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    db.init_app(app)
    migrate.init_app(app, db)
    from . import models  # noqa: F401 register models with SQLAlchemy
    jwt.init_app(app)
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": app.config.get("ALLOWED_ORIGINS", ["*"])}},
        supports_credentials=True,
    )
    bcrypt.init_app(app)
    limiter.init_app(app)
    compress.init_app(app)

    # Error handlers (no stack traces / secrets leaked)
    from app.utils.error_handlers import register_error_handlers

    register_error_handlers(app)

    # JWT error handlers
    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        return {"error": "token_expired", "message": "The token has expired"}, 401

    @jwt.invalid_token_loader
    def invalid_token_callback(reason):
        return {"error": "invalid_token", "message": "Invalid token"}, 401

    @jwt.unauthorized_loader
    def unauthorized_callback(reason):
        return {"error": "authorization_required", "message": "Authorization header is required"}, 401

    @jwt.revoked_token_loader
    def revoked_token_callback(jwt_header, jwt_payload):
        return {"error": "token_revoked", "message": "The token has been revoked"}, 401

    # Register blueprints
    from app.routes.auth import auth_bp
    from app.routes.driver import driver_bp
    from app.routes.trips import trips_bp
    from app.routes.earnings import earnings_bp
    from app.routes.quests import quests_bp
    from app.routes.notifications import notifications_bp
    from app.routes.maps import maps_bp
    from app.routes.parcels import parcels_bp
    from app.routes.uploads import uploads_bp
    from app.routes.settings import settings_bp
    from app.routes.admin import admin_bp
    from app.routes.health import health_bp
    from app.routes.vehicles import vehicles_bp

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp, url_prefix="/api/v1")
    app.register_blueprint(driver_bp, url_prefix="/api/v1")
    app.register_blueprint(trips_bp, url_prefix="/api/v1")
    app.register_blueprint(earnings_bp, url_prefix="/api/v1")
    app.register_blueprint(quests_bp, url_prefix="/api/v1")
    app.register_blueprint(notifications_bp, url_prefix="/api/v1")
    app.register_blueprint(maps_bp, url_prefix="/api/v1")
    app.register_blueprint(parcels_bp, url_prefix="/api/v1")
    app.register_blueprint(uploads_bp, url_prefix="/api/v1")
    app.register_blueprint(settings_bp, url_prefix="/api/v1")
    app.register_blueprint(admin_bp, url_prefix="/api/v1")
    app.register_blueprint(vehicles_bp, url_prefix="/api/v1")
    app.register_blueprint(vehicles_bp, name="vehicles_alias", url_prefix="/api")

    @app.cli.command("seed-vehicles")
    def seed_vehicles_command():
        """Create or update the four supported vehicle catalog records."""
        from app.services.vehicle_catalog import seed_vehicle_catalog
        seed_vehicle_catalog()
        print("Vehicle catalog seeded.")

    @app.get("/")
    def root():
        return {"name": "Driver's Hub API", "version": "1.0.0", "status": "ok"}

    return app


def _validate_production_config(app):
    if app.config.get("APP_ENV") != "production" or app.config.get("TESTING"):
        return

    missing = []
    if app.config["SECRET_KEY"] == "dev-secret-change-me" or len(app.config["SECRET_KEY"]) < 32:
        missing.append("SECRET_KEY")
    if app.config["JWT_SECRET_KEY"] == "dev-jwt-secret-change-me" or len(app.config["JWT_SECRET_KEY"]) < 32:
        missing.append("JWT_SECRET_KEY")
    if app.config.get("SQLALCHEMY_DATABASE_URI", "").startswith("sqlite:"):
        missing.append("DATABASE_URL (use a production database)")
    if not app.config.get("GOOGLE_MAPS_API_KEY"):
        missing.append("GOOGLE_MAPS_API_KEY")
    origins = app.config.get("ALLOWED_ORIGINS", [])
    if not origins or any(not origin.startswith("https://") for origin in origins):
        missing.append("ALLOWED_ORIGINS (HTTPS origins only)")
    if any(
        not app.config.get(name, "").startswith("https://")
        for name in ("FRONTEND_URL", "APP_BASE_URL", "BACKEND_BASE_URL")
    ):
        missing.append("FRONTEND_URL, APP_BASE_URL, and BACKEND_BASE_URL (HTTPS URLs)")
    private_documents_dir = app.config.get("PRIVATE_DOCUMENTS_DIR", "")
    if (
        not app.config.get("PRIVATE_DOCUMENTS_DIR_EXPLICIT")
        or not os.path.isabs(private_documents_dir)
    ):
        missing.append("PRIVATE_DOCUMENTS_DIR (persistent private storage)")
    if missing:
        raise RuntimeError(
            "Production configuration is incomplete: " + ", ".join(missing)
        )
