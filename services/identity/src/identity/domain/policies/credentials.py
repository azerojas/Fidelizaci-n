import re
from datetime import timedelta
from itertools import pairwise

from identity.domain.errors import WeakPassword, WeakPin

LOCKS = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1)]
FREE_FAILURES = 4


def check_password(password: str, email: str) -> None:
    lowered = password.lower()
    if len(password) < 12 or len(set(lowered)) < 5 or email.split("@")[0] in lowered:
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
