"""Add parcel pricing, marketplace, and delivery history fields.

Revision ID: c40e6dc3a921
Revises: b81d2a6f4c9e
"""
from alembic import op
import sqlalchemy as sa


revision = "c40e6dc3a921"
down_revision = "b81d2a6f4c9e"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("negotiations", schema=None) as batch_op:
        batch_op.alter_column("driver_id", existing_type=sa.Integer(), nullable=True)

    op.create_table(
        "delivery_quotes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sender_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("pickup_place_id", sa.String(length=255), nullable=False),
        sa.Column("destination_place_id", sa.String(length=255), nullable=False),
        sa.Column("distance_meters", sa.Integer(), nullable=False),
        sa.Column("distance_miles", sa.Numeric(10, 2), nullable=False),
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
    op.create_index("ix_delivery_quotes_sender_id", "delivery_quotes", ["sender_id"], unique=False)

    with op.batch_alter_table("trips", schema=None) as batch_op:
        batch_op.add_column(sa.Column("order_type", sa.String(length=20), nullable=False, server_default="ride"))
        batch_op.add_column(sa.Column("order_reference", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("idempotency_key", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("delivery_quote_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("route_distance_meters", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("distance_miles", sa.Numeric(10, 2), nullable=True))
        batch_op.add_column(sa.Column("billable_miles", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("rate_per_mile_ksh", sa.Numeric(12, 2), nullable=True))
        batch_op.add_column(sa.Column("delivery_fee_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("original_delivery_fee_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("proposed_price_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("minimum_delivery_fee_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("maximum_delivery_fee_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("agreed_delivery_fee_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("route_duration_seconds", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("route_polyline", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("parcel_category", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("parcel_weight_kg", sa.Numeric(10, 2), nullable=True))
        batch_op.add_column(sa.Column("parcel_description", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("is_fragile", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("parcel_photo_url", sa.String(length=1000), nullable=True))
        batch_op.add_column(sa.Column("sender_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("sender_phone", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("recipient_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("recipient_phone", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("pickup_instructions", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("delivery_instructions", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("confirmed_at", sa.DateTime(), nullable=True))
        batch_op.create_foreign_key("fk_trips_delivery_quote_id_delivery_quotes", "delivery_quotes", ["delivery_quote_id"], ["id"], ondelete="SET NULL")
        batch_op.create_unique_constraint("uq_trips_delivery_quote_id", ["delivery_quote_id"])
        batch_op.create_unique_constraint("uq_trip_sender_idempotency", ["sender_id", "idempotency_key"])
        batch_op.create_index("ix_trips_order_type", ["order_type"], unique=False)
        batch_op.create_index("ix_trips_order_reference", ["order_reference"], unique=True)

    with op.batch_alter_table("negotiation_offers", schema=None) as batch_op:
        batch_op.add_column(sa.Column("recipient_role", sa.String(length=20), nullable=False, server_default="customer"))
        batch_op.add_column(sa.Column("responded_by_role", sa.String(length=20), nullable=True))
    op.execute(sa.text(
        "UPDATE negotiation_offers SET recipient_role = "
        "CASE WHEN offered_by = 'sender' THEN 'driver' ELSE 'customer' END"
    ))

    op.create_table(
        "delivery_status_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("trip_id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("previous_status", sa.String(length=50), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_delivery_status_history_trip_id", "delivery_status_history", ["trip_id"], unique=False)


def downgrade():
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM negotiations WHERE driver_id IS NULL LIMIT 1"
    )).first():
        raise RuntimeError("Cannot downgrade while order-level parcel negotiations exist")

    op.drop_index("ix_delivery_status_history_trip_id", table_name="delivery_status_history")
    op.drop_table("delivery_status_history")
    with op.batch_alter_table("negotiation_offers", schema=None) as batch_op:
        batch_op.drop_column("responded_by_role")
        batch_op.drop_column("recipient_role")
    with op.batch_alter_table("trips", schema=None) as batch_op:
        batch_op.drop_index("ix_trips_order_reference")
        batch_op.drop_index("ix_trips_order_type")
        batch_op.drop_constraint("uq_trip_sender_idempotency", type_="unique")
        batch_op.drop_constraint("uq_trips_delivery_quote_id", type_="unique")
        batch_op.drop_constraint("fk_trips_delivery_quote_id_delivery_quotes", type_="foreignkey")
        for column in (
            "confirmed_at",
            "delivery_instructions",
            "pickup_instructions",
            "recipient_phone",
            "recipient_name",
            "sender_phone",
            "sender_name",
            "parcel_photo_url",
            "is_fragile",
            "parcel_description",
            "parcel_weight_kg",
            "parcel_category",
            "route_polyline",
            "route_duration_seconds",
            "agreed_delivery_fee_ksh",
            "maximum_delivery_fee_ksh",
            "minimum_delivery_fee_ksh",
            "proposed_price_ksh",
            "original_delivery_fee_ksh",
            "delivery_fee_ksh",
            "rate_per_mile_ksh",
            "billable_miles",
            "distance_miles",
            "route_distance_meters",
            "delivery_quote_id",
            "idempotency_key",
            "order_reference",
            "order_type",
        ):
            batch_op.drop_column(column)
    op.drop_index("ix_delivery_quotes_sender_id", table_name="delivery_quotes")
    op.drop_table("delivery_quotes")
    with op.batch_alter_table("negotiations", schema=None) as batch_op:
        batch_op.alter_column("driver_id", existing_type=sa.Integer(), nullable=False)
