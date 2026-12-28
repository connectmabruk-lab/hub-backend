"""Add customer profiles and parcel orders to trips.

Revision ID: 91d2e80bcf6a
Revises: 7048db305b15
Create Date: 2026-12-28
"""
from alembic import op
import sqlalchemy as sa


revision = "91d2e80bcf6a"
down_revision = "7048db305b15"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("full_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("phone_number", sa.String(length=50), nullable=True))

    fk_name = "trips_driver_id_fkey" if op.get_bind().dialect.name == "postgresql" else "fk_trips_driver_id_drivers"
    naming_convention = {"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}
    with op.batch_alter_table("trips", naming_convention=naming_convention) as batch_op:
        batch_op.drop_constraint(fk_name, type_="foreignkey")
        batch_op.alter_column("driver_id", existing_type=sa.Integer(), nullable=True)
        batch_op.create_foreign_key(
            "fk_trips_driver_id_drivers",
            "drivers",
            ["driver_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.add_column(sa.Column("customer_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("order_reference", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("order_type", sa.String(length=20), nullable=False, server_default="ride"))
        batch_op.add_column(sa.Column("route_distance_meters", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("distance_miles", sa.Numeric(10, 4), nullable=True))
        batch_op.add_column(sa.Column("rate_per_mile_ksh", sa.Numeric(8, 2), nullable=True))
        batch_op.add_column(sa.Column("delivery_fee_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("route_duration_seconds", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("route_polyline", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("parcel_category", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("parcel_weight_kg", sa.Numeric(18, 6), nullable=True))
        batch_op.add_column(sa.Column("parcel_description", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("is_fragile", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("sender_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("sender_phone", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("recipient_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("recipient_phone", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("pickup_instructions", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("delivery_instructions", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("idempotency_key", sa.String(length=100), nullable=True))
        batch_op.create_foreign_key("fk_trips_customer_id_users", "users", ["customer_id"], ["id"], ondelete="SET NULL")
        batch_op.create_unique_constraint("uq_trips_order_reference", ["order_reference"])
        batch_op.create_unique_constraint("uq_trip_customer_idempotency", ["customer_id", "idempotency_key"])
        batch_op.create_index("ix_trips_customer_id", ["customer_id"], unique=False)
        batch_op.create_index("ix_trips_order_type", ["order_type"], unique=False)
        batch_op.create_index("ix_trips_customer_created", ["customer_id", "created_at"], unique=False)
        batch_op.create_index("ix_trips_queue", ["order_type", "trip_status", "driver_id"], unique=False)


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT 1 FROM trips WHERE order_type = 'parcel' LIMIT 1")).first():
        raise RuntimeError("Parcel orders exist; refusing to discard them during downgrade.")
    if bind.execute(sa.text("SELECT 1 FROM users WHERE role = 'customer' LIMIT 1")).first():
        raise RuntimeError("Customer accounts exist; refusing to discard their profile fields during downgrade.")

    naming_convention = {"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}
    with op.batch_alter_table("trips", naming_convention=naming_convention) as batch_op:
        batch_op.drop_index("ix_trips_queue")
        batch_op.drop_index("ix_trips_customer_created")
        batch_op.drop_index("ix_trips_order_type")
        batch_op.drop_index("ix_trips_customer_id")
        batch_op.drop_constraint("uq_trip_customer_idempotency", type_="unique")
        batch_op.drop_constraint("uq_trips_order_reference", type_="unique")
        batch_op.drop_constraint("fk_trips_customer_id_users", type_="foreignkey")
        batch_op.drop_constraint("fk_trips_driver_id_drivers", type_="foreignkey")
        for column in (
            "idempotency_key", "delivery_instructions", "pickup_instructions", "recipient_phone",
            "recipient_name", "sender_phone", "sender_name", "is_fragile", "parcel_description",
            "parcel_weight_kg", "parcel_category", "route_polyline", "route_duration_seconds",
            "delivery_fee_ksh", "rate_per_mile_ksh", "distance_miles", "route_distance_meters",
            "order_type", "order_reference", "customer_id",
        ):
            batch_op.drop_column(column)
        batch_op.alter_column("driver_id", existing_type=sa.Integer(), nullable=False)
        batch_op.create_foreign_key(
            "fk_trips_driver_id_drivers",
            "drivers",
            ["driver_id"],
            ["id"],
            ondelete="CASCADE",
        )

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("phone_number")
        batch_op.drop_column("full_name")
