"""Add vehicle catalog and vehicle relationships.

Revision ID: f6a1c2d3e4b5
Revises: e19a4b6c72d1
"""
from alembic import op
import sqlalchemy as sa
from datetime import datetime, timezone


revision = "f6a1c2d3e4b5"
down_revision = "e19a4b6c72d1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vehicles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("manufacturer", sa.String(length=100), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=False),
        sa.Column("vehicle_type", sa.String(length=50), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("image_url", sa.String(length=1000), nullable=True),
        sa.Column("xray_asset_url", sa.String(length=1000), nullable=True),
        sa.Column("cargo_capacity_kg", sa.Numeric(10, 2), nullable=False),
        sa.Column("maximum_dimensions", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("vehicle_type"),
    )
    with op.batch_alter_table("drivers", schema=None) as batch_op:
        batch_op.add_column(sa.Column("vehicle_id", sa.Integer(), nullable=True))
        batch_op.create_index("ix_drivers_vehicle_id", ["vehicle_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_drivers_vehicle_id",
            "vehicles",
            ["vehicle_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("trips", schema=None) as batch_op:
        batch_op.add_column(sa.Column("vehicle_id", sa.Integer(), nullable=True))
        batch_op.create_index("ix_trips_vehicle_id", ["vehicle_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_trips_vehicle_id",
            "vehicles",
            ["vehicle_id"],
            ["id"],
            ondelete="SET NULL",
        )

    records = (
        ("Scania", "R-Series", "truck", "Scania R-Series Truck with Trailer",
         "Tractor head with enclosed cargo trailer for heavy cargo.", "/assets/vehicles/scania-r-series.webp",
         "/assets/vehicles/scania-trailer-xray.svg", "20000"),
        ("Toyota", "HiAce", "van", "Toyota HiAce Delivery Van",
         "Enclosed commercial delivery van for medium cargo.", "/assets/vehicles/toyota-hiace.webp",
         "/assets/vehicles/toyota-hiace-xray.svg", "1500"),
        ("Yamaha", "FZ", "motorbike", "Yamaha FZ Delivery Motorcycle",
         "Delivery motorcycle with rear cargo compartment.", "/assets/vehicles/yamaha-fz.webp",
         "/assets/vehicles/yamaha-delivery-xray.svg", "30"),
        ("Configurable", "Cargo Bicycle", "bicycle", "Cargo Bicycle",
         "Cargo bicycle with rear carrier or delivery box.", "/assets/vehicles/cargo-bicycle.webp",
         "/assets/vehicles/cargo-bicycle-xray.svg", "15"),
    )
    connection = op.get_bind()
    now = datetime.now(timezone.utc)
    for manufacturer, model, vehicle_type, display_name, description, image_url, xray_url, capacity in records:
        existing = connection.execute(
            sa.text("SELECT id FROM vehicles WHERE vehicle_type = :vehicle_type"),
            {"vehicle_type": vehicle_type},
        ).first()
        if existing:
            connection.execute(
                sa.text(
                    "UPDATE vehicles SET manufacturer=:manufacturer, model=:model, display_name=:display_name, "
                    "description=:description, image_url=:image_url, xray_asset_url=:xray_asset_url, "
                    "cargo_capacity_kg=:capacity, status='active', is_active=true, updated_at=:now "
                    "WHERE vehicle_type=:vehicle_type"
                ),
                {"manufacturer": manufacturer, "model": model, "display_name": display_name,
                 "description": description, "image_url": image_url, "xray_asset_url": xray_url,
                 "capacity": capacity, "now": now, "vehicle_type": vehicle_type},
            )
        else:
            connection.execute(
                sa.text(
                    "INSERT INTO vehicles "
                    "(manufacturer, model, vehicle_type, display_name, description, image_url, xray_asset_url, "
                    "cargo_capacity_kg, status, is_active, created_at, updated_at) "
                    "VALUES (:manufacturer, :model, :vehicle_type, :display_name, :description, :image_url, "
                    ":xray_asset_url, :capacity, 'active', true, :now, :now)"
                ),
                {"manufacturer": manufacturer, "model": model, "vehicle_type": vehicle_type,
                 "display_name": display_name, "description": description, "image_url": image_url,
                 "xray_asset_url": xray_url, "capacity": capacity, "now": now},
            )

    connection.execute(sa.text(
        "UPDATE drivers SET vehicle_id = "
        "(SELECT id FROM vehicles WHERE vehicles.vehicle_type = drivers.vehicle_category) "
        "WHERE vehicle_category IS NOT NULL"
    ))
    connection.execute(sa.text(
        "UPDATE trips SET vehicle_id = "
        "(SELECT id FROM vehicles WHERE vehicles.vehicle_type = trips.required_vehicle_category) "
        "WHERE required_vehicle_category IS NOT NULL"
    ))


def downgrade():
    with op.batch_alter_table("trips", schema=None) as batch_op:
        batch_op.drop_constraint("fk_trips_vehicle_id", type_="foreignkey")
        batch_op.drop_index("ix_trips_vehicle_id")
        batch_op.drop_column("vehicle_id")
    with op.batch_alter_table("drivers", schema=None) as batch_op:
        batch_op.drop_constraint("fk_drivers_vehicle_id", type_="foreignkey")
        batch_op.drop_index("ix_drivers_vehicle_id")
        batch_op.drop_column("vehicle_id")
    op.drop_table("vehicles")
