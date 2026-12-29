import re


EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_REGEX = re.compile(r"^\+?[0-9\s\-]{7,}$")


def validate_email(email):
    return bool(email and EMAIL_REGEX.match(email))


def validate_password(password):
    return bool(password and len(password) >= 6)


def validate_phone(phone):
    if phone is None or phone == "":
        return True
    normalized = re.sub(r"[\s\-]", "", phone)
    return bool(re.match(r"^(?:\+254|254|0)(?:7|1)\d{8}$", normalized))


def cents(value):
    try:
        return int(round(float(value) * 100))
    except (TypeError, ValueError):
        return 0
