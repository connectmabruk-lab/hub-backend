import os


def google_maps_configured():
    return bool(os.environ.get("GOOGLE_MAPS_SERVER_API_KEY"))


def cloudinary_configured():
    return all([
        os.environ.get("CLOUDINARY_CLOUD_NAME"),
        os.environ.get("CLOUDINARY_API_KEY"),
        os.environ.get("CLOUDINARY_API_SECRET"),
    ])
