"""Add delivery marketplace data without replacing production parcel history.

Revision ID: f384b7d60a21
Revises: e4c1269f08b3
"""
from alembic import op
import sqlalchemy as sa


revision = "f384b7d60a21"
down_revision = "e4c1269f08b3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "delivery_quotes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sender_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("pickup_place_id", sa.String(length=512), nullable=False),
        sa.Column("destination_place_id", sa.String(length=512), nullable=False),
        sa.Column("distance_meters", sa.Integer(), nullable=False),
        sa.Column("distance_miles", sa.Numeric(10, 4), nullable=False),
        sa.Column("billable_miles", sa.Integer(), nullable=False),
        sa.Column("rate_per_mile_ksh", sa.Numeric(12, 2), nullable=False),
        sa.Column("delivery_fee_ksh", sa.Integer(), nullable=False),
        sa.Column("minimum_delivery_fee_ksh", sa.Integer(), nullable=False),
        sa.Column("maximum_delivery_fee_ksh", sa.Integer(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("route_polyline", sa.Text(), nullable=False),
        sa.Column("pickup", sa.JSON(), nullable=False),
        sa.Column("destination", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["sender_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_delivery_quotes_sender_id", "delivery_quotes", ["sender_id"])

    with op.batch_alter_table("trips") as batch_op:
        batch_op.add_column(sa.Column("required_vehicle_category", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("proposed_price_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("minimum_delivery_fee_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("maximum_delivery_fee_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("quest_published_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("delivery_quote_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_trips_delivery_quote_id_delivery_quotes",
            "delivery_quotes",
            ["delivery_quote_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_unique_constraint("uq_trips_delivery_quote_id", ["delivery_quote_id"])
        batch_op.create_index(
            "ix_trips_parcel_dispatch",
            ["order_type", "trip_status", "required_vehicle_category", "created_at"],
        )

    op.create_table(
        "delivery_marketplace_negotiations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("trip_id", sa.Integer(), nullable=False),
        sa.Column("driver_id", sa.Integer(), nullable=True),
        sa.Column("sender_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("current_offer_cents", sa.BigInteger(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["driver_id"], ["drivers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sender_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "trip_id",
            "driver_id",
            name="uq_delivery_marketplace_negotiation_trip_driver",
        ),
    )
    op.create_index(
        "ix_delivery_marketplace_negotiations_trip_id",
        "delivery_marketplace_negotiations",
        ["trip_id"],
    )
    op.create_index(
        "ix_delivery_marketplace_negotiations_driver_id",
        "delivery_marketplace_negotiations",
        ["driver_id"],
    )
    op.create_index(
        "ix_delivery_marketplace_negotiations_sender_id",
        "delivery_marketplace_negotiations",
        ["sender_id"],
    )
    op.create_index(
        "ix_delivery_marketplace_negotiations_status",
        "delivery_marketplace_negotiations",
        ["status"],
    )

    op.create_table(
        "delivery_marketplace_negotiation_offers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("negotiation_id", sa.Integer(), nullable=False),
        sa.Column("offered_by", sa.String(length=20), nullable=False),
        sa.Column("recipient_role", sa.String(length=20), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("responded_by_role", sa.String(length=20), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["negotiation_id"],
            ["delivery_marketplace_negotiations.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_delivery_marketplace_negotiation_offers_negotiation_id",
        "delivery_marketplace_negotiation_offers",
        ["negotiation_id"],
    )

    op.create_table(
        "delivery_status_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("trip_id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("previous_status", sa.String(length=50), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_delivery_status_history_trip_id", "delivery_status_history", ["trip_id"])

    with op.batch_alter_table("notifications") as batch_op:
        batch_op.add_column(sa.Column("event_type", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("resource_type", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("resource_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("payload", sa.JSON(), nullable=True))
        batch_op.create_index("ix_notifications_event_type", ["event_type"])
        batch_op.create_index("ix_notifications_user_created", ["user_id", "created_at"])

    with op.batch_alter_table("drivers") as batch_op:
        batch_op.add_column(sa.Column("verification_submitted_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("verification_reviewed_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("verification_reviewed_by", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("verification_rejection_reason", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("passport_photo_uploaded_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("licence_front_uploaded_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("licence_back_uploaded_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("vehicle_photo_uploaded_at", sa.DateTime(), nullable=True))
        batch_op.create_foreign_key(
            "fk_drivers_verification_reviewer",
            "users",
            ["verification_reviewed_by"],
            ["id"],
            ondelete="SET NULL",
        )
    op.execute(sa.text(
        "UPDATE drivers SET "
        "passport_photo_uploaded_at = CASE WHEN passport_photo_path IS NOT NULL THEN COALESCE(updated_at, created_at) END, "
        "licence_front_uploaded_at = CASE WHEN licence_front_path IS NOT NULL THEN COALESCE(updated_at, created_at) END, "
        "licence_back_uploaded_at = CASE WHEN licence_back_path IS NOT NULL THEN COALESCE(updated_at, created_at) END, "
        "vehicle_photo_uploaded_at = CASE WHEN vehicle_photo_path IS NOT NULL THEN COALESCE(updated_at, created_at) END, "
        "verification_submitted_at = CASE WHEN verification_status != 'incomplete' THEN COALESCE(updated_at, created_at) END"
    ))


def downgrade():
    connection = op.get_bind()
    tables = set(sa.inspect(connection).get_table_names())
    negotiations_table = (
        "delivery_marketplace_negotiations"
        if "delivery_marketplace_negotiations" in tables
        else "negotiations" if "negotiations" in tables else None
    )
    offers_table = (
        "delivery_marketplace_negotiation_offers"
        if "delivery_marketplace_negotiation_offers" in tables
        else "negotiation_offers" if "negotiation_offers" in tables else None
    )
    has_negotiations = (
        connection.execute(sa.text(f"SELECT 1 FROM {negotiations_table} LIMIT 1")).first()
        if negotiations_table
        else None
    )
    has_offers = (
        connection.execute(sa.text(f"SELECT 1 FROM {offers_table} LIMIT 1")).first()
        if offers_table
        else None
    )
    has_quotes = connection.execute(sa.text("SELECT 1 FROM delivery_quotes LIMIT 1")).first()
    has_status_history = connection.execute(sa.text("SELECT 1 FROM delivery_status_history LIMIT 1")).first()
    if has_negotiations or has_offers or has_quotes or has_status_history:
        raise RuntimeError("Marketplace data exists; refusing to discard it during downgrade.")

    with op.batch_alter_table("drivers") as batch_op:
        batch_op.drop_constraint("fk_drivers_verification_reviewer", type_="foreignkey")
        batch_op.drop_column("vehicle_photo_uploaded_at")
        batch_op.drop_column("licence_back_uploaded_at")
        batch_op.drop_column("licence_front_uploaded_at")
        batch_op.drop_column("passport_photo_uploaded_at")
        batch_op.drop_column("verification_rejection_reason")
        batch_op.drop_column("verification_reviewed_by")
        batch_op.drop_column("verification_reviewed_at")
        batch_op.drop_column("verification_submitted_at")

    with op.batch_alter_table("notifications") as batch_op:
        batch_op.drop_index("ix_notifications_user_created")
        batch_op.drop_index("ix_notifications_event_type")
        batch_op.drop_column("payload")
        batch_op.drop_column("resource_id")
        batch_op.drop_column("resource_type")
        batch_op.drop_column("event_type")

    op.drop_index("ix_delivery_status_history_trip_id", table_name="delivery_status_history")
    op.drop_table("delivery_status_history")
    if offers_table:
        op.drop_table(offers_table)
    if negotiations_table:
        op.drop_table(negotiations_table)

    with op.batch_alter_table("trips") as batch_op:
        batch_op.drop_index("ix_trips_parcel_dispatch")
        batch_op.drop_constraint("uq_trips_delivery_quote_id", type_="unique")
        batch_op.drop_constraint("fk_trips_delivery_quote_id_delivery_quotes", type_="foreignkey")
        batch_op.drop_column("delivery_quote_id")
        batch_op.drop_column("quest_published_at")
        batch_op.drop_column("maximum_delivery_fee_ksh")
        batch_op.drop_column("minimum_delivery_fee_ksh")
        batch_op.drop_column("proposed_price_ksh")
        batch_op.drop_column("required_vehicle_category")

    op.drop_index("ix_delivery_quotes_sender_id", table_name="delivery_quotes")
    op.drop_table("delivery_quotes")
