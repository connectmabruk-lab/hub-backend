from app.extensions import db
from app.models.vehicle import Vehicle


VEHICLE_CATALOG = (
    {
        "manufacturer": "Scania",
        "model": "R-Series",
        "vehicle_type": "truck",
        "display_name": "Scania R-Series Truck with Trailer",
        "description": "Tractor head with enclosed cargo trailer for heavy cargo.",
        "image_url": "/assets/vehicles/scania-r-series.webp",
        "xray_asset_url": "/assets/vehicles/scania-trailer-xray.svg",
        "cargo_capacity_kg": 20000,
        "maximum_dimensions": {"length_m": 13.6, "width_m": 2.5, "height_m": 4.0},
    },
    {
        "manufacturer": "Toyota",
        "model": "HiAce",
        "vehicle_type": "van",
        "display_name": "Toyota HiAce Delivery Van",
        "description": "Enclosed commercial delivery van for medium cargo.",
        "image_url": "/assets/vehicles/toyota-hiace.webp",
        "xray_asset_url": "/assets/vehicles/toyota-hiace-xray.svg",
        "cargo_capacity_kg": 1500,
        "maximum_dimensions": {"length_m": 2.8, "width_m": 1.7, "height_m": 1.6},
    },
    {
        "manufacturer": "Yamaha",
        "model": "FZ",
        "vehicle_type": "motorbike",
        "display_name": "Yamaha FZ Delivery Motorcycle",
        "description": "Delivery motorcycle with rear cargo compartment.",
        "image_url": "/assets/vehicles/yamaha-fz.webp",
        "xray_asset_url": "/assets/vehicles/yamaha-delivery-xray.svg",
        "cargo_capacity_kg": 30,
        "maximum_dimensions": {"length_m": 0.6, "width_m": 0.5, "height_m": 0.5},
    },
    {
        "manufacturer": "Configurable",
        "model": "Cargo Bicycle",
        "vehicle_type": "bicycle",
        "display_name": "Cargo Bicycle",
        "description": "Cargo bicycle with rear carrier or delivery box.",
        "image_url": "/assets/vehicles/cargo-bicycle.webp",
        "xray_asset_url": "/assets/vehicles/cargo-bicycle-xray.svg",
        "cargo_capacity_kg": 15,
        "maximum_dimensions": {"length_m": 0.8, "width_m": 0.6, "height_m": 0.6},
    },
)


def seed_vehicle_catalog():
    for record in VEHICLE_CATALOG:
        vehicle = Vehicle.query.filter_by(vehicle_type=record["vehicle_type"]).first()
        if vehicle is None:
            vehicle = Vehicle(**record)
            db.session.add(vehicle)
        else:
            for key, value in record.items():
                setattr(vehicle, key, value)
            vehicle.status = "active"
            vehicle.is_active = True
    db.session.commit()
