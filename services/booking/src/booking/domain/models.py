from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

LIMA = ZoneInfo("America/Lima")
STEP = timedelta(minutes=15)
HOLD = timedelta(minutes=10)
MAX_AHEAD = timedelta(days=60)


@dataclass(frozen=True, slots=True)
class Service:
    id: UUID
    name: str
    duration_minutes: int
    price_cents: int
    deposit_cents: int


@dataclass(frozen=True, slots=True)
class Resource:
    id: UUID
    branch_id: UUID
    name: str
    service_ids: list[UUID]


@dataclass(frozen=True, slots=True)
class Opening:
    weekday: int
    opens: time
    closes: time


@dataclass(frozen=True, slots=True)
class Booking:
    id: UUID
    branch_id: UUID
    resource_id: UUID
    service_id: UUID
    customer_id: UUID
    starts_at: datetime
    ends_at: datetime
    status: str
    deposit_cents: int
    hold_expires_at: datetime | None = None
    payment_id: UUID | None = None
    version: int = 1


def fits(openings: list[Opening], starts_at: datetime, ends_at: datetime) -> bool:
    start, end = starts_at.astimezone(LIMA), ends_at.astimezone(LIMA)
    return any(
        item.weekday == start.weekday()
        and datetime.combine(start.date(), item.opens, LIMA) <= start
        and end <= datetime.combine(start.date(), item.closes, LIMA)
        and (start - datetime.combine(start.date(), item.opens, LIMA)) % STEP == timedelta(0)
        for item in openings
    )


def free_slots(
    day: date,
    duration: timedelta,
    openings: list[Opening],
    busy: list[tuple[datetime, datetime]],
    now: datetime,
) -> list[datetime]:
    slots = []
    for item in sorted(openings, key=lambda opening: opening.opens):
        if item.weekday != day.weekday():
            continue
        start = datetime.combine(day, item.opens, LIMA)
        closes = datetime.combine(day, item.closes, LIMA)
        while start + duration <= closes:
            taken = any(start < end and begin < start + duration for begin, end in busy)
            if start > now and not taken:
                slots.append(start)
            start += STEP
    return slots
