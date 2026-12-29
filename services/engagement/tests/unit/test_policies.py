from datetime import UTC, datetime, timedelta
from uuid import uuid7

import pytest
from engagement.domain.policies import (
    Segment,
    allowed_push_endpoint,
    allowed_review_url,
    distance_m,
    estimated_lift,
    expired,
    in_control,
    may_send,
    visible_count,
)


def test_sending_hours_are_from_lima() -> None:
    allowed = [hour for hour in range(24) if may_send(datetime(2027, 1, 5, hour, tzinfo=UTC))]
    assert allowed == [0, *range(14, 24)]


def test_control_group_is_stable_and_near_ten_percent() -> None:
    promotion = uuid7()
    people = [uuid7() for _ in range(5000)]
    control = [person for person in people if in_control(promotion, person)]
    assert 400 < len(control) < 600
    assert all(in_control(promotion, person) for person in control)


def test_distance_is_rounded_up() -> None:
    assert distance_m(-12.0464, -77.0428, -12.0464, -77.0428) == 0
    assert distance_m(-12.0464, -77.0428, -12.0482, -77.0428) == 225
    assert distance_m(-12.0464, -77.0428, -13.5320, -71.9675) > 500_000
    assert distance_m(0, 0, 0, 180) > 20_000_000


def test_small_counts_are_hidden() -> None:
    assert [visible_count(total) for total in range(5)] == [0, None, None, 3, 4]


def test_nearby_offers_expire() -> None:
    now = datetime(2027, 1, 5, 15, tzinfo=UTC)
    assert expired(Segment.NEARBY, now - timedelta(minutes=16), now)
    assert not expired(Segment.NEARBY, now - timedelta(minutes=5), now)
    assert not expired(Segment.ALL, now - timedelta(days=1), now)


def test_lift_needs_enough_control() -> None:
    assert estimated_lift(270, 27, 29, 1) is None
    assert estimated_lift(270, 27, 30, 3) == 0.0


@pytest.mark.parametrize(
    ("url", "valid"),
    [
        ("https://fcm.googleapis.com/fcm/send/abc", True),
        ("https://web.push.apple.com/abc", True),
        ("http://fcm.googleapis.com/abc", False),
        ("https://fcm.googleapis.com.evil.com/abc", False),
        ("https://evilpush.apple.com/abc", False),
        ("https://user@fcm.googleapis.com/abc", False),
        ("https://fcm.googleapis.com:8443/abc", False),
        ("https://169.254.169.254/latest", False),
        ("https://localhost/", False),
        ("https://[", False),
    ],
)
def test_push_endpoints(url: str, valid: bool) -> None:
    assert allowed_push_endpoint(url) is valid


@pytest.mark.parametrize(
    ("url", "valid"),
    [
        ("https://g.page/r/CabcdEFGH/review", True),
        ("https://maps.app.goo.gl/abc123", True),
        ("https://search.google.com/local/writereview?placeid=ChIJ123", True),
        ("https://www.google.com/maps/place/Cafe/@-12.1,-77.0,17z", True),
        ("https://www.google.com/url?q=https://evil.example", False),
        ("https://goo.gl/abc123", False),
        ("https://g.page/", False),
        ("http://g.page/r/abc/review", False),
        ("https://g.page.evil.example/r/abc", False),
        ("https://user@g.page/r/abc", False),
        ("https://g.page:8443/r/abc", False),
        ("javascript:alert(1)", False),
        ("https://[", False),
    ],
)
def test_review_links(url: str, valid: bool) -> None:
    assert allowed_review_url(url) is valid
