import os


def is_configured():
    return all([
        os.environ.get("CLOUDINARY_CLOUD_NAME"),
        os.environ.get("CLOUDINARY_API_KEY"),
        os.environ.get("CLOUDINARY_API_SECRET"),
    ])


def config_status():
    return {
        "configured": is_configured(),
        "cloud_name": os.environ.get("CLOUDINARY_CLOUD_NAME", ""),
        "secure": os.environ.get("CLOUDINARY_SECURE", "true").lower() == "true",
    }
