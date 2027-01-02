"""Store one active GPS location per driver.

Revision ID: d1c9a5e7b204
Revises: 91d5c7e2a4b8
"""
from alembic import op
import sqlalchemy as sa


revision = "d1c9a5e7b204"
down_revision = "91d5c7e2a4b8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "driver_locations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("driver_id", sa.Integer(), nullable=False),
        sa.Column("trip_id", sa.Integer(), nullable=False),
        sa.Column("latitude", sa.Numeric(10, 7), nullable=False),
        sa.Column("longitude", sa.Numeric(10, 7), nullable=False),
        sa.Column("accuracy_meters", sa.Numeric(8, 2), nullable=True),
        sa.Column("remaining_distance_meters", sa.Integer(), nullable=True),
        sa.Column("remaining_duration_seconds", sa.Integer(), nullable=True),
        sa.Column("route_polyline", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["driver_id"], ["drivers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("driver_id"),
    )
    op.create_index("ix_driver_locations_trip_id", "driver_locations", ["trip_id"])
    op.create_index("ix_driver_locations_updated_at", "driver_locations", ["updated_at"])


def downgrade():
    op.drop_index("ix_driver_locations_updated_at", table_name="driver_locations")
    op.drop_index("ix_driver_locations_trip_id", table_name="driver_locations")
    op.drop_table("driver_locations")
