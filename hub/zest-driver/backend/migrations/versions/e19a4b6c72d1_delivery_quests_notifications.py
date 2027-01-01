"""Add parcel quest publication and structured notification data.

Revision ID: e19a4b6c72d1
Revises: c40e6dc3a921
"""
from alembic import op
import sqlalchemy as sa


revision = "e19a4b6c72d1"
down_revision = "c40e6dc3a921"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("drivers", schema=None) as batch_op:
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

    with op.batch_alter_table("trips", schema=None) as batch_op:
        batch_op.add_column(sa.Column("required_vehicle_category", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("quest_published_at", sa.DateTime(), nullable=True))
        batch_op.create_index(
            "ix_trips_parcel_dispatch",
            ["order_type", "trip_status", "required_vehicle_category", "created_at"],
            unique=False,
        )

    with op.batch_alter_table("notifications", schema=None) as batch_op:
        batch_op.add_column(sa.Column("event_type", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("resource_type", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("resource_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("payload", sa.JSON(), nullable=True))
        batch_op.create_index("ix_notifications_event_type", ["event_type"], unique=False)
        batch_op.create_index("ix_notifications_user_created", ["user_id", "created_at"], unique=False)


def downgrade():
    with op.batch_alter_table("notifications", schema=None) as batch_op:
        batch_op.drop_index("ix_notifications_user_created")
        batch_op.drop_index("ix_notifications_event_type")
        batch_op.drop_column("payload")
        batch_op.drop_column("resource_id")
        batch_op.drop_column("resource_type")
        batch_op.drop_column("event_type")

    with op.batch_alter_table("trips", schema=None) as batch_op:
        batch_op.drop_index("ix_trips_parcel_dispatch")
        batch_op.drop_column("quest_published_at")
        batch_op.drop_column("required_vehicle_category")

    with op.batch_alter_table("drivers", schema=None) as batch_op:
        batch_op.drop_constraint("fk_drivers_verification_reviewer", type_="foreignkey")
        batch_op.drop_column("vehicle_photo_uploaded_at")
        batch_op.drop_column("licence_back_uploaded_at")
        batch_op.drop_column("licence_front_uploaded_at")
        batch_op.drop_column("passport_photo_uploaded_at")
        batch_op.drop_column("verification_rejection_reason")
        batch_op.drop_column("verification_reviewed_by")
        batch_op.drop_column("verification_reviewed_at")
        batch_op.drop_column("verification_submitted_at")
