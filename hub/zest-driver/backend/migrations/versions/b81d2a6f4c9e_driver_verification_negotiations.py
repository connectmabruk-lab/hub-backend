"""Add driver verification fields and delivery negotiations

Revision ID: b81d2a6f4c9e
Revises: 7048db305b15
"""
from alembic import op
import sqlalchemy as sa


revision = "b81d2a6f4c9e"
down_revision = "a2f5c80d19b3"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("drivers", schema=None) as batch_op:
        batch_op.add_column(sa.Column("age", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("passport_photo_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("licence_front_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("licence_back_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("vehicle_photo_path", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("vehicle_plate", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("vehicle_category", sa.String(length=100), nullable=True))
        batch_op.alter_column("verification_status", server_default="incomplete")

    with op.batch_alter_table("trips", schema=None) as batch_op:
        batch_op.add_column(sa.Column("sender_id", sa.Integer(), nullable=True))
        batch_op.alter_column("driver_id", existing_type=sa.Integer(), nullable=True)
        batch_op.create_foreign_key("fk_trips_sender_id_users", "users", ["sender_id"], ["id"], ondelete="SET NULL")
        batch_op.create_index("ix_trips_sender_id", ["sender_id"], unique=False)

    op.create_table(
        "negotiations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("trip_id", sa.Integer(), nullable=False),
        sa.Column("driver_id", sa.Integer(), nullable=False),
        sa.Column("sender_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("current_offer_cents", sa.BigInteger(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["driver_id"], ["drivers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sender_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("trip_id", "driver_id", name="uq_negotiation_trip_driver"),
    )
    op.create_index("ix_negotiations_trip_id", "negotiations", ["trip_id"], unique=False)
    op.create_index("ix_negotiations_driver_id", "negotiations", ["driver_id"], unique=False)
    op.create_index("ix_negotiations_sender_id", "negotiations", ["sender_id"], unique=False)
    op.create_index("ix_negotiations_status", "negotiations", ["status"], unique=False)

    op.create_table(
        "negotiation_offers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("negotiation_id", sa.Integer(), nullable=False),
        sa.Column("offered_by", sa.String(length=20), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["negotiation_id"], ["negotiations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_negotiation_offers_negotiation_id", "negotiation_offers", ["negotiation_id"], unique=False)


def downgrade():
    op.drop_index("ix_negotiation_offers_negotiation_id", table_name="negotiation_offers")
    op.drop_table("negotiation_offers")
    op.drop_index("ix_negotiations_status", table_name="negotiations")
    op.drop_index("ix_negotiations_sender_id", table_name="negotiations")
    op.drop_index("ix_negotiations_driver_id", table_name="negotiations")
    op.drop_index("ix_negotiations_trip_id", table_name="negotiations")
    op.drop_table("negotiations")
    with op.batch_alter_table("trips", schema=None) as batch_op:
        batch_op.drop_index("ix_trips_sender_id")
        batch_op.drop_constraint("fk_trips_sender_id_users", type_="foreignkey")
        batch_op.drop_column("sender_id")
        batch_op.alter_column("driver_id", existing_type=sa.Integer(), nullable=False)
    with op.batch_alter_table("drivers", schema=None) as batch_op:
        batch_op.drop_column("vehicle_category")
        batch_op.drop_column("vehicle_plate")
        batch_op.drop_column("vehicle_photo_path")
        batch_op.drop_column("licence_back_path")
        batch_op.drop_column("licence_front_path")
        batch_op.drop_column("passport_photo_path")
        batch_op.drop_column("age")
