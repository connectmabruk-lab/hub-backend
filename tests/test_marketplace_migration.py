from datetime import datetime

from flask_migrate import upgrade
from sqlalchemy import inspect, text

from app import create_app
from app.extensions import db
from config import Config


def _migration_app(database_path):
    class MigrationTestConfig(Config):
        TESTING = True
        SECRET_KEY = "test-secret"
        JWT_SECRET_KEY = "test-jwt-secret"
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{database_path}"

    return create_app(MigrationTestConfig)


def test_marketplace_migration_preserves_existing_negotiation_tables(tmp_path):
    app = _migration_app(tmp_path / "legacy.db")

    with app.app_context():
        upgrade(revision="e4c1269f08b3")
        with db.engine.begin() as connection:
            connection.exec_driver_sql(
                """
                CREATE TABLE negotiations (
                    id INTEGER PRIMARY KEY,
                    trip_id INTEGER NOT NULL,
                    driver_id INTEGER NOT NULL,
                    sender_id INTEGER NOT NULL,
                    status VARCHAR(50) NOT NULL,
                    current_offer_cents BIGINT,
                    expires_at DATETIME,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            )
            connection.exec_driver_sql(
                """
                CREATE TABLE negotiation_offers (
                    id INTEGER PRIMARY KEY,
                    negotiation_id INTEGER NOT NULL,
                    offered_by VARCHAR(20) NOT NULL,
                    amount_cents BIGINT NOT NULL,
                    message TEXT,
                    status VARCHAR(50) NOT NULL,
                    created_at DATETIME NOT NULL
                )
                """
            )
            connection.execute(
                text(
                    """
                    INSERT INTO negotiations
                        (id, trip_id, driver_id, sender_id, status, created_at, updated_at)
                    VALUES (7, 11, 13, 17, 'open', :now, :now)
                    """
                ),
                {"now": datetime(2026, 1, 1)},
            )
            connection.execute(
                text(
                    """
                    INSERT INTO negotiation_offers
                        (id, negotiation_id, offered_by, amount_cents, status, created_at)
                    VALUES (19, 7, 'driver', 25000, 'pending', :now)
                    """
                ),
                {"now": datetime(2026, 1, 1)},
            )

        upgrade(revision="head")

        tables = set(inspect(db.engine).get_table_names())
        assert {
            "negotiations",
            "negotiation_offers",
            "delivery_marketplace_negotiations",
            "delivery_marketplace_negotiation_offers",
        }.issubset(tables)
        assert db.session.execute(
            text("SELECT id, current_offer_cents FROM negotiations")
        ).one() == (7, None)
        assert db.session.execute(
            text("SELECT id, negotiation_id FROM negotiation_offers")
        ).one() == (19, 7)


def test_namespace_migration_renames_prior_marketplace_tables(tmp_path):
    app = _migration_app(tmp_path / "prior-marketplace.db")
    with app.app_context():
        upgrade(revision="e4c1269f08b3")
        with db.engine.begin() as connection:
            connection.exec_driver_sql(
                """
                CREATE TABLE negotiations (
                    id INTEGER PRIMARY KEY,
                    trip_id INTEGER NOT NULL,
                    driver_id INTEGER,
                    sender_id INTEGER NOT NULL,
                    status VARCHAR(50) NOT NULL,
                    current_offer_cents BIGINT,
                    expires_at DATETIME,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    CONSTRAINT uq_negotiation_trip_driver UNIQUE (trip_id, driver_id)
                )
                """
            )
            connection.exec_driver_sql(
                """
                CREATE TABLE negotiation_offers (
                    id INTEGER PRIMARY KEY,
                    negotiation_id INTEGER NOT NULL REFERENCES negotiations(id),
                    offered_by VARCHAR(20) NOT NULL,
                    recipient_role VARCHAR(20) NOT NULL,
                    amount_cents BIGINT NOT NULL,
                    message TEXT,
                    status VARCHAR(50) NOT NULL,
                    responded_by_role VARCHAR(20),
                    created_at DATETIME NOT NULL
                )
                """
            )
            connection.exec_driver_sql(
                "UPDATE alembic_version SET version_num = 'f384b7d60a21'"
            )
            connection.execute(
                text(
                    """
                    INSERT INTO negotiations
                        (id, trip_id, driver_id, sender_id, status, created_at, updated_at)
                    VALUES (23, 31, 37, 41, 'open', :now, :now)
                    """
                ),
                {"now": datetime(2026, 1, 1)},
            )
            connection.execute(
                text(
                    """
                    INSERT INTO negotiation_offers
                        (id, negotiation_id, offered_by, recipient_role, amount_cents, status, created_at)
                    VALUES (43, 23, 'driver', 'customer', 27000, 'pending', :now)
                    """
                ),
                {"now": datetime(2026, 1, 1)},
            )

        upgrade(revision="head")

        tables = set(inspect(db.engine).get_table_names())
        assert "negotiations" not in tables
        assert "negotiation_offers" not in tables
        assert "delivery_marketplace_negotiations" in tables
        assert "delivery_marketplace_negotiation_offers" in tables
        assert db.session.execute(
            text("SELECT id, current_offer_cents FROM delivery_marketplace_negotiations")
        ).one() == (23, None)
        assert db.session.execute(
            text("SELECT id, negotiation_id FROM delivery_marketplace_negotiation_offers")
        ).one() == (43, 23)
