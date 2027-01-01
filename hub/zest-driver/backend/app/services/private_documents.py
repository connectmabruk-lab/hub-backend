import os

from flask import current_app


REQUIRED_DRIVER_DOCUMENT_FIELDS = (
    "passport_photo_path",
    "licence_front_path",
    "vehicle_photo_path",
)


def private_driver_document_path(path, driver_user_id):
    if not isinstance(path, str) or not path:
        return None

    documents_root = current_app.config.get("PRIVATE_DOCUMENTS_DIR")
    if not documents_root:
        return None
    driver_root = os.path.realpath(os.path.join(documents_root, str(driver_user_id)))
    canonical_path = os.path.realpath(path)
    try:
        path_is_private = os.path.commonpath((driver_root, canonical_path)) == driver_root
    except ValueError:
        path_is_private = False
    if not path_is_private or not os.path.isfile(canonical_path):
        return None
    return canonical_path


def has_required_driver_documents(driver):
    return bool(driver) and all(
        private_driver_document_path(getattr(driver, field), driver.user_id)
        for field in REQUIRED_DRIVER_DOCUMENT_FIELDS
    )
