import hashlib
import math
from datetime import datetime, timedelta
from enum import StrEnum
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

LIMA = ZoneInfo("America/Lima")
ATTRIBUTION = timedelta(days=7)
WEEKLY_CAP = 2
CONTROL_PERCENT = 10
MIN_CONTROL = 30
MIN_VISIBLE = 3
MAX_DAYS_AWAY = 3650
NEAR_RADII = (200, 250, 300)
MAX_RADIUS = 300
DISTANCE_STEP = 25
NEARBY_WINDOW = timedelta(minutes=15)
EARTH_RADIUS = 6_371_000
PUSH_HOSTS = (
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    ".push.apple.com",
    ".notify.windows.com",
)


REVIEW_PLACES = {
    "g.page": "/",
    "maps.app.goo.gl": "/",
    "goo.gl": "/maps/",
    "maps.google.com": "/",
    "search.google.com": "/local/writereview",
    "google.com": "/maps/",
    "www.google.com": "/maps/",
    "www.google.com.pe": "/maps/",
}


class Group(StrEnum):
    NEW = "NEW"
    REGULAR = "REGULAR"
    AWAY = "AWAY"
    LOST = "LOST"
    NEVER = "NEVER"


class Segment(StrEnum):
    ALL = "ALL"
    INACTIVE = "INACTIVE"
    BALANCE = "BALANCE"
    VISITS = "VISITS"
    SPENT = "SPENT"
    NEARBY = "NEARBY"


def may_send(moment: datetime) -> bool:
    return 9 <= moment.astimezone(LIMA).hour < 20


def expired(segment: str, scheduled_at: datetime, now: datetime) -> bool:
    return segment == Segment.NEARBY and now - scheduled_at > NEARBY_WINDOW


def distance_m(latitude: float, longitude: float, other_lat: float, other_lon: float) -> int:
    here, there = math.radians(latitude), math.radians(other_lat)
    half_lat = math.radians(other_lat - latitude) / 2
    half_lon = math.radians(other_lon - longitude) / 2
    chord = math.sin(half_lat) ** 2 + math.cos(here) * math.cos(there) * math.sin(half_lon) ** 2
    metres = 2 * EARTH_RADIUS * math.asin(math.sqrt(min(chord, 1)))
    return math.ceil(metres / DISTANCE_STEP) * DISTANCE_STEP


def visible_count(total: int) -> int | None:
    return total if total == 0 or total >= MIN_VISIBLE else None


def in_control(promotion_id: UUID, customer_id: UUID) -> bool:
    digest = hashlib.sha256(promotion_id.bytes + customer_id.bytes).digest()
    return int.from_bytes(digest[:4]) % 100 < CONTROL_PERCENT


def estimated_lift(sent: int, converted: int, control: int, control_converted: int) -> float | None:
    if control < MIN_CONTROL or sent == 0:
        return None
    return round(converted / sent - control_converted / control, 4)


def allowed_review_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    start = REVIEW_PLACES.get(parts.hostname or "")
    secure = parts.scheme == "https" and port in (None, 443) and "@" not in parts.netloc
    return secure and start is not None and len(parts.path) > 1 and parts.path.startswith(start)


def allowed_push_endpoint(url: str) -> bool:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname or ""
    known = any(
        host.endswith(item) if item.startswith(".") else host == item for item in PUSH_HOSTS
    )
    return parts.scheme == "https" and port in (None, 443) and not parts.username and known
