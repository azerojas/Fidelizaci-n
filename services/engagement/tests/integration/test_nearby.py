import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

import asyncpg
import pytest
from engagement.send import purge_nearby, send_due
from engagement_testing import consent
from service_kit.db import make_engine

SHOP = {"latitude": -12.0464, "longitude": -77.0428}
AT_230 = {"latitude": -12.0484, "longitude": -77.0428}
FAR = {"latitude": -12.0564, "longitude": -77.0428}
OFFER = {"title": "2x1 ahora", "body": "Muestra este aviso", "segment": "NEARBY"}


@pytest.fixture(autouse=True)
def open_hours(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("engagement.adapters.routes.may_send", lambda _: True)
    monkeypatch.setattr("engagement.application.promotions.may_send", lambda _: True)


async def member(shop: Any, place: dict[str, float], location: bool = True) -> UUID:
    customer = uuid7()
    await consent(shop, customer)
    if location:
        await consent(shop, customer, version=2, purpose="LOCATION")
    await shop.ok("PUT", "/me/location", customer, place)
    return customer


async def deliver(database: Any) -> int:
    worker, app = make_engine(database.url("worker"), 2), make_engine(database.url("app"), 2)
    await purge_nearby(worker)
    total = await send_due(worker, app, None, datetime.now(UTC))
    await worker.dispose()
    await app.dispose()
    return total


async def titles(shop: Any, customer: UUID) -> list[str]:
    return [item["title"] for item in await shop.ok("GET", "/me/notices", customer)]


async def counts(shop: Any) -> tuple[int | None, int | None]:
    zone = (await shop.ok("GET", "/nearby"))[0]
    return zone["within_200"], zone["within_300"]


async def test_offer_reaches_only_people_nearby(shop: Any, other: Any, database: Any) -> None:
    await shop.ok("PUT", f"/nearby/{uuid7()}", "admin", SHOP)
    assert await counts(shop) == (0, 0)
    here, edge = await member(shop, SHOP), await member(shop, AT_230)
    far, silent = await member(shop, FAR), await member(shop, SHOP, location=False)
    stranger = await member(other, SHOP)
    assert await counts(shop) == (None, None)
    await shop.ok("POST", "/promotions", "admin", OFFER | {"threshold": 200})
    assert await deliver(database) == 1
    assert await titles(shop, here) == ["2x1 ahora"]
    for customer in (edge, far, silent, stranger):
        assert await titles(shop, customer) == []
    await shop.ok("POST", "/promotions", "admin", OFFER | {"threshold": 300})
    assert await deliver(database) == 2
    assert await titles(shop, edge) == ["2x1 ahora"]


async def test_counts_never_reveal_who(shop: Any) -> None:
    await shop.ok("PUT", f"/nearby/{uuid7()}", "admin", SHOP)
    await asyncio.gather(*(member(shop, SHOP) for _ in range(3)))
    await member(shop, AT_230)
    assert await counts(shop) == (3, 4)
    response = await shop.call("GET", "/customers?segment=NEARBY&threshold=200")
    assert response.status_code == 422


async def test_position_is_not_stored(shop: Any, admin_db: asyncpg.Connection) -> None:
    await shop.ok("PUT", f"/nearby/{uuid7()}", "admin", SHOP)
    customer = await member(shop, AT_230)
    rows = await admin_db.fetch("SELECT * FROM nearby WHERE customer_id = $1", customer)
    assert [set(row.keys()) for row in rows] == [
        {"tenant_id", "branch_id", "customer_id", "distance_m", "seen_at"}
    ]
    await shop.ok("PUT", "/me/location", customer, FAR)
    assert await counts(shop) == (0, 0)


@pytest.mark.parametrize("way", ["location", "marketing", "clear", "erased", "old"])
async def test_leaving_stops_the_offer(
    shop: Any, database: Any, admin_db: asyncpg.Connection, way: str
) -> None:
    await shop.ok("PUT", f"/nearby/{uuid7()}", "admin", SHOP)
    customer = await member(shop, SHOP)
    if way == "location":
        await consent(shop, customer, False, 3, "LOCATION")
        await shop.ok("PUT", "/me/location", customer, SHOP)
    elif way == "marketing":
        await consent(shop, customer, False, 3)
    elif way == "clear":
        await shop.ok("DELETE", "/me/location", customer)
    elif way == "erased":
        await shop.push(shop.event("customer.erased", {"customer_id": str(customer)}, 5))
    else:
        await admin_db.execute(
            "UPDATE nearby SET seen_at = now() - interval '16 minutes' WHERE customer_id = $1",
            customer,
        )
    assert await counts(shop) == (0, 0)
    await shop.ok("POST", "/promotions", "admin", OFFER | {"threshold": 300})
    assert await deliver(database) == 0
    assert await titles(shop, customer) == []


async def test_nearby_rules(shop: Any, other: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    branch = uuid7()
    await shop.ok("PUT", f"/nearby/{branch}", "admin", SHOP)
    for extra in ({"threshold": 5000}, {"threshold": 200, "scheduled_at": "2027-01-01T00:00Z"}):
        assert (await shop.call("POST", "/promotions", "admin", OFFER | extra)).status_code == 422
    for wrong in ({"latitude": 91}, {"longitude": 181}):
        response = await shop.call("PUT", "/me/location", uuid7(), SHOP | wrong)
        assert response.status_code == 422
    assert (await shop.call("PUT", f"/nearby/{branch}", "cashier", SHOP)).status_code == 403
    await other.ok("DELETE", f"/nearby/{branch}")
    assert await other.ok("GET", "/nearby") == []
    assert len(await shop.ok("GET", "/nearby")) == 1
    monkeypatch.setattr("engagement.adapters.routes.may_send", lambda _: False)
    late = await shop.call("POST", "/promotions", "admin", OFFER | {"threshold": 200})
    assert late.json()["title"] == "outside_hours"
