from datetime import UTC, date, datetime, time, timedelta

from booking.domain.models import LIMA, Opening, fits, free_slots
from hypothesis import given
from hypothesis import strategies as st

DAY = date(2027, 3, 1)
OPENINGS = [Opening(0, time(9), time(12)), Opening(0, time(14), time(18))]
PAST = datetime(2027, 1, 1, tzinfo=UTC)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 3, 1, hour, minute, tzinfo=LIMA)


def test_slots_skip_busy_and_breaks() -> None:
    slots = free_slots(DAY, timedelta(hours=1), OPENINGS, [(at(9), at(10))], PAST)
    assert slots[0] == at(10)
    assert at(11, 15) not in slots
    assert slots[-1] == at(17)


def test_past_slots_are_hidden() -> None:
    assert free_slots(DAY, timedelta(hours=1), OPENINGS, [], at(16, 50)) == [at(17)]


@given(st.sampled_from([15, 30, 45, 60, 90]), st.integers(0, 8 * 4))
def test_every_slot_fits_and_avoids_busy(minutes: int, offset: int) -> None:
    duration = timedelta(minutes=minutes)
    busy = (at(9) + offset * timedelta(minutes=15), at(10) + offset * timedelta(minutes=15))
    for slot in free_slots(DAY, duration, OPENINGS, [busy], PAST):
        assert fits(OPENINGS, slot, slot + duration)
        assert slot >= busy[1] or slot + duration <= busy[0]


def test_misaligned_or_outside_does_not_fit() -> None:
    assert not fits(OPENINGS, at(9, 7), at(9, 37))
    assert not fits(OPENINGS, at(11, 45), at(12, 15))
    assert not fits(OPENINGS, at(9) + timedelta(days=1), at(10) + timedelta(days=1))
