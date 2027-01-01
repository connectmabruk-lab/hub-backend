"""Namespace marketplace tables after the additive marketplace migration.

Revision ID: a6c7f1d92e41
Revises: f384b7d60a21
"""
from alembic import op
import sqlalchemy as sa


revision = "a6c7f1d92e41"
down_revision = "f384b7d60a21"
branch_labels = None
depends_on = None


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if (
        "negotiations" in tables
        and "delivery_marketplace_negotiations" not in tables
    ):
        op.rename_table("negotiations", "delivery_marketplace_negotiations")

    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if (
        "negotiation_offers" in tables
        and "delivery_marketplace_negotiation_offers" not in tables
    ):
        op.rename_table(
            "negotiation_offers",
            "delivery_marketplace_negotiation_offers",
        )


def downgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if (
        "delivery_marketplace_negotiation_offers" in tables
        and "negotiation_offers" not in tables
    ):
        op.rename_table(
            "delivery_marketplace_negotiation_offers",
            "negotiation_offers",
        )

    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if (
        "delivery_marketplace_negotiations" in tables
        and "negotiations" not in tables
    ):
        op.rename_table("delivery_marketplace_negotiations", "negotiations")
