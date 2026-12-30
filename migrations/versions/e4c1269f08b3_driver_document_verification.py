"""Add private driver verification document metadata.

Revision ID: e4c1269f08b3
Revises: b81d2a6f4c9e
"""
from alembic import op
import sqlalchemy as sa


revision = "e4c1269f08b3"
down_revision = "b81d2a6f4c9e"
branch_labels = None
depends_on = None


def upgrade():
    existing_columns = {
        column["name"] for column in sa.inspect(op.get_bind()).get_columns("drivers")
    }
    with op.batch_alter_table("drivers") as batch_op:
        columns = (
            ("age", sa.Integer()),
            ("passport_photo_path", sa.String(length=500)),
            ("licence_front_path", sa.String(length=500)),
            ("licence_back_path", sa.String(length=500)),
            ("vehicle_photo_path", sa.String(length=500)),
            ("vehicle_plate", sa.String(length=50)),
            ("vehicle_category", sa.String(length=100)),
        )
        for name, column_type in columns:
            if name not in existing_columns:
                batch_op.add_column(sa.Column(name, column_type, nullable=True))
        batch_op.alter_column(
            "verification_status",
            existing_type=sa.String(length=50),
            server_default="incomplete",
        )


def downgrade():
    # These columns may have existed before this migration was introduced.
    pass
