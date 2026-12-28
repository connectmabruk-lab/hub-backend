"""Persist parcel negotiations and confirmation details.

Revision ID: c4a71f39b2d8
Revises: 91d2e80bcf6a
"""
from alembic import op
import sqlalchemy as sa


revision = "c4a71f39b2d8"
down_revision = "91d2e80bcf6a"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("trips") as batch_op:
        batch_op.add_column(sa.Column("original_delivery_fee_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("agreed_delivery_fee_ksh", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("negotiation_status", sa.String(length=30), nullable=True))
        batch_op.add_column(sa.Column("confirmed_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("parcel_photo_url", sa.String(length=1000), nullable=True))

    op.execute(
        sa.text(
            "UPDATE trips SET original_delivery_fee_ksh = delivery_fee_ksh, "
            "agreed_delivery_fee_ksh = delivery_fee_ksh, "
            "negotiation_status = 'confirmed', confirmed_at = created_at "
            "WHERE order_type = 'parcel'"
        )
    )

    op.create_table(
        "parcel_negotiation_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("trip_id", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("actor_role", sa.String(length=20), nullable=False),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("amount_ksh", sa.Integer(), nullable=True),
        sa.Column("offer_event_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["offer_event_id"],
            ["parcel_negotiation_events.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("parcel_negotiation_events") as batch_op:
        batch_op.create_index("ix_parcel_negotiation_events_trip_id", ["trip_id"])
        batch_op.create_index("ix_parcel_negotiation_events_actor_user_id", ["actor_user_id"])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM parcel_negotiation_events LIMIT 1")).first():
        raise RuntimeError("Parcel negotiation history exists; refusing to discard it.")

    op.drop_table("parcel_negotiation_events")
    with op.batch_alter_table("trips") as batch_op:
        batch_op.drop_column("parcel_photo_url")
        batch_op.drop_column("confirmed_at")
        batch_op.drop_column("negotiation_status")
        batch_op.drop_column("agreed_delivery_fee_ksh")
        batch_op.drop_column("original_delivery_fee_ksh")
