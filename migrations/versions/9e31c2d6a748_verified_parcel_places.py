"""Persist Google-verified parcel places.

Revision ID: 9e31c2d6a748
Revises: c4a71f39b2d8
"""
from alembic import op
import sqlalchemy as sa


revision = "9e31c2d6a748"
down_revision = "c4a71f39b2d8"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("trips") as batch_op:
        batch_op.add_column(sa.Column("pickup_place_id", sa.String(length=512), nullable=True))
        batch_op.add_column(sa.Column("destination_place_id", sa.String(length=512), nullable=True))


def downgrade():
    with op.batch_alter_table("trips") as batch_op:
        batch_op.drop_column("destination_place_id")
        batch_op.drop_column("pickup_place_id")
