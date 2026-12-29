import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import asyncpg
from engagement.send import send_due
from engagement_testing import NOON, consent, pay
from fastapi import FastAPI
from platform_testing import assert_protected, assert_retention, assert_rls
from service_kit.db import make_engine
from service_kit.retention import PLATFORM

ENDPOINT = "https://fcm.googleapis.com/fcm/send/"


class Pushes:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.ttls: list[int] = []

    async def send(
        self, endpoint: str, p256dh: str, auth: str, title: str, body: str, ttl: int
    ) -> bool:
        self.ttls.append(ttl)
        self.sent.append(endpoint)
        return not endpoint.endswith("gone")


async def run(database: Any, sender: Any = None, now: datetime = NOON, times: int = 1) -> int:
    worker, app = make_engine(database.url("worker"), 5), make_engine(database.url("app"), 5)
    counts = await asyncio.gather(*(send_due(worker, app, sender, now) for _ in range(times)))
    await worker.dispose()
    await app.dispose()
    return sum(counts)


async def promote(shop: Any, segment: str = "ALL", threshold: int = 0, **extra: Any) -> Any:
    body = {
        "title": "2x1 en café",
        "body": "Solo hoy",
        "segment": segment,
        "threshold": threshold,
        "scheduled_at": "2026-01-01T00:00:00Z",
    }
    return await shop.ok("POST", "/promotions", "admin", body | extra)


async def notices(shop: Any, customer: UUID) -> list[str]:
    return [item["title"] for item in await shop.ok("GET", "/me/notices", customer)]


async def test_only_consented_customers_receive(shop: Any, database: Any) -> None:
    yes, no, withdrawn, erased = (uuid7() for _ in range(4))
    await consent(shop, yes)
    await pay(shop, no)
    await consent(shop, withdrawn)
    await consent(shop, erased)
    await shop.push(shop.event("customer.erased", {"customer_id": str(erased)}, 5))
    await promote(shop)
    await consent(shop, withdrawn, False, 2)
    await consent(shop, withdrawn, True, 1)
    assert await run(database, times=3) == 1
    assert await notices(shop, yes) == ["2x1 en café"]
    for customer in (no, withdrawn, erased):
        assert await notices(shop, customer) == []


async def test_weekly_cap_and_hours(shop: Any, database: Any) -> None:
    customer = uuid7()
    await consent(shop, customer)
    for _ in range(4):
        await promote(shop)
    midnight = NOON.replace(hour=5)
    assert await run(database, now=midnight) == 0
    await run(database, times=2)
    assert len(await notices(shop, customer)) == 2


async def test_segments(shop: Any, database: Any) -> None:
    near, old = uuid7(), uuid7()
    for customer in (near, old):
        await consent(shop, customer)
    await shop.push(shop.event("stamp.granted", {"customer_id": str(near), "balance": 8}, 4))
    await shop.push(shop.event("stamp.granted", {"customer_id": str(near), "balance": 1}, 3))
    await pay(shop, old, moment=datetime.now(UTC) - timedelta(days=40))
    for query, expected in (
        ("segment=BALANCE&threshold=8", near),
        ("segment=INACTIVE&threshold=30", old),
        ("segment=SPENT&threshold=3000", old),
    ):
        found = await shop.ok("GET", f"/customers?{query}")
        assert [item["customer_id"] for item in found] == [str(expected)]


async def test_attribution_counts_once_and_refund_undoes_it(shop: Any, database: Any) -> None:
    customer, payment = uuid7(), uuid7()
    await consent(shop, customer)
    promotion = await promote(shop)
    await pay(shop, customer, moment=datetime.now(UTC) - timedelta(hours=1))
    await run(database)
    assert await pay(shop, customer, payment) == "CONVERTED"
    assert await pay(shop, customer, payment) == "DUPLICATE"
    assert await pay(shop, customer) == "RECORDED"
    path = f"/promotions/{promotion['id']}/results"
    results = await shop.ok("GET", path)
    assert (results["sent"], results["converted"], results["amount_cents"]) == (1, 1, 3000)
    assert results["estimated_lift"] is None
    await shop.push(shop.event("payment.refunded", {"payment_id": str(payment)}))
    assert (await shop.ok("GET", path))["converted"] == 0


async def test_attribution_window_is_seven_days(shop: Any, database: Any) -> None:
    customer = uuid7()
    await consent(shop, customer)
    await promote(shop)
    await run(database)
    assert await pay(shop, customer, moment=datetime.now(UTC) + timedelta(days=8)) == "RECORDED"


async def test_refund_before_match_is_ignored(shop: Any) -> None:
    customer, payment = uuid7(), uuid7()
    await shop.push(shop.event("payment.refunded", {"payment_id": str(payment)}))
    assert await pay(shop, customer, payment) == "DUPLICATE"


async def test_push_subscriptions(shop: Any, database: Any, admin_db: asyncpg.Connection) -> None:
    customer = uuid7()
    await consent(shop, customer)
    keys = {"p256dh": "A" * 87, "auth": "B" * 22}
    for name in ("ok", "gone"):
        body = keys | {"endpoint": ENDPOINT + name}
        await shop.ok("POST", "/me/push-subscriptions", customer, body)
    internal = keys | {"endpoint": "https://metadata.google.internal/"}
    response = await shop.call("POST", "/me/push-subscriptions", customer, internal)
    assert response.status_code == 422
    await promote(shop)
    pushes = Pushes()
    await run(database, pushes)
    assert sorted(pushes.sent) == [ENDPOINT + "gone", ENDPOINT + "ok"]
    query = "SELECT count(*) FROM push_subscription WHERE customer_id = $1"
    assert await admin_db.fetchval(query, customer) == 1


async def test_service_notices_do_not_need_marketing(shop: Any) -> None:
    customer = uuid7()
    event = shop.event("reward.unlocked", {"customer_id": str(customer)})
    await shop.push(event)
    assert await shop.push(event) == "DUPLICATE"
    assert await notices(shop, customer) == ["Tienes un premio"]
    await shop.ok("POST", "/me/notices/read", customer)
    assert (await shop.ok("GET", "/me/notices", customer))[0]["read_at"]


async def test_other_business_is_isolated(shop: Any, other: Any) -> None:
    await pay(shop, uuid7())
    promotion = await promote(shop)
    path = f"/promotions/{promotion['id']}"
    assert (await other.call("GET", f"{path}/results")).status_code == 404
    assert (await other.call("POST", f"{path}/cancel")).status_code == 404
    assert await other.ok("GET", "/customers") == []
    assert (await shop.call("POST", "/promotions", "cashier", {})).status_code == 403
    await shop.ok("POST", f"{path}/cancel")


async def test_routes_and_tables_are_protected(app: FastAPI, client: Any, database: Any) -> None:
    await assert_protected(client, app.openapi(), public=0)
    await assert_rls(database, set())


async def test_cleanup_removes_only_what_expired(
    database: Any, admin_db: asyncpg.Connection
) -> None:
    await assert_retention(admin_db, database.url("worker"), PLATFORM)


async def test_impossible_values_are_rejected(shop: Any) -> None:
    body = {"title": "2x1 en café", "body": "Solo hoy", "segment": "ALL"}
    for change in (
        {"segment": "INACTIVE", "threshold": 100_000_000},
        {"title": "2x1\x00 en café"},
        {"scheduled_at": "9999-12-31T23:59:59-05:00"},
        {"scheduled_at": "0001-01-01T00:00:00+14:00"},
    ):
        response = await shop.call("POST", "/promotions", "admin", body | change)
        assert response.status_code == 422, change
    query = "/customers?segment=INACTIVE&threshold=100000000"
    assert (await shop.call("GET", query, "admin")).status_code == 422
    link = {"url": "https://g.page/r/abc\x00"}
    assert (await shop.call("PUT", f"/reviews/{uuid7()}", "admin", link)).status_code == 422


async def test_an_old_impossible_promotion_does_not_stop_the_rest(
    shop: Any, other: Any, database: Any, admin_db: asyncpg.Connection
) -> None:
    customer = uuid7()
    await consent(shop, uuid7())
    await consent(other, customer)
    broken = await promote(shop, "INACTIVE", 30)
    await admin_db.execute(
        "UPDATE promotion SET threshold = 100000000 WHERE id = $1::text::uuid", broken["id"]
    )
    await promote(other)
    await run(database)
    assert await notices(other, customer) == ["2x1 en café"]
