"""Persist parcel billable miles.

Revision ID: a2f5c80d19b3
Revises: 9e31c2d6a748
"""
from alembic import op
import sqlalchemy as sa


revision = "a2f5c80d19b3"
down_revision = "9e31c2d6a748"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("trips") as batch_op:
        batch_op.add_column(sa.Column("billable_miles", sa.Integer(), nullable=True))


def downgrade():
    with op.batch_alter_table("trips") as batch_op:
        batch_op.drop_column("billable_miles")
