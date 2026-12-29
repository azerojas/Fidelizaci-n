import re
from datetime import timedelta
from itertools import pairwise

from identity.domain.errors import WeakPassword, WeakPin

LOCKS = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1)]
FREE_FAILURES = 4
MIN_OWNER = 3
MIN_OWN_TEXT = 5
COMMON = (
    "contraseña",
    "contrasena",
    "password",
    "qwertyuiop",
    "qwerty",
    "asdfgh",
    "abc123",
    "administrador",
    "admin",
    "bienvenido",
    "fidelizacion",
    "1234567890",
    "123456",
    "1234",
    "123",
)


def is_sequence(text: str) -> bool:
    steps = {ord(after) - ord(before) for before, after in pairwise(text)}
    return steps <= {0, 1, -9}


def check_password(password: str, email: str) -> None:
    lowered = password.lower()
    owner = email.split("@")[0]
    rest = lowered
    for word in COMMON:
        rest = rest.replace(word, "")
    if (
        len(password) < 12
        or len(set(lowered)) < 5
        or (len(owner) >= MIN_OWNER and owner in lowered)
        or is_sequence(lowered)
        or len(rest) < MIN_OWN_TEXT
    ):
        raise WeakPassword


def check_pin(pin: str) -> None:
    if not re.fullmatch(r"[0-9]{6}", pin):
        raise WeakPin
    steps = {int(after) - int(before) for before, after in pairwise(pin)}
    if len(set(pin)) < 3 or steps in ({1}, {-1}):
        raise WeakPin


def lock_after(failures: int) -> timedelta | None:
    if failures <= FREE_FAILURES:
        return None
    return LOCKS[min(failures - FREE_FAILURES, len(LOCKS)) - 1]
