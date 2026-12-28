import re

from identity.domain.errors import InvalidPhone


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"[\s()-]", "", raw)
    match = re.fullmatch(r"(?:\+?51)?(9[0-9]{8})", digits)
    if match is None:
        raise InvalidPhone
    return f"+51{match[1]}"


def mask_phone(phone: str) -> str:
    return f"*** *** {phone[-3:]}"


def normalize_email(raw: str) -> str:
    return raw.strip().lower()
