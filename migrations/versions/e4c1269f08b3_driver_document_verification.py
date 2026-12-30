"""Add private driver verification document metadata.

Revision ID: e4c1269f08b3
Revises: a2f5c80d19b3
"""
from alembic import op
import sqlalchemy as sa


revision = "e4c1269f08b3"
down_revision = "a2f5c80d19b3"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("drivers") as batch_op:
        batch_op.add_column(sa.Column("age", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("passport_photo_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("licence_front_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("licence_back_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("vehicle_photo_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("vehicle_plate", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("vehicle_category", sa.String(length=100), nullable=True))
        batch_op.alter_column(
            "verification_status",
            existing_type=sa.String(length=50),
            server_default="incomplete",
        )


def downgrade():
    with op.batch_alter_table("drivers") as batch_op:
        batch_op.alter_column(
            "verification_status",
            existing_type=sa.String(length=50),
            server_default=None,
        )
        batch_op.drop_column("vehicle_category")
        batch_op.drop_column("vehicle_plate")
        batch_op.drop_column("vehicle_photo_path")
        batch_op.drop_column("licence_back_path")
        batch_op.drop_column("licence_front_path")
        batch_op.drop_column("passport_photo_path")
        batch_op.drop_column("age")
