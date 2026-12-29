import json
from pathlib import Path
from typing import Any
from uuid import uuid7

import asyncpg
import httpx
from jsonschema import Draft202012Validator, FormatChecker
from loyalty.maintenance import PURGE
from loyalty.reconcile import find_mismatches
from platform_testing import assert_retention
from service_kit.db import make_engine
from service_kit.messaging import PubSubPublisher, outbox_age_seconds, publish_pending

CONTRACTS = Path(__file__).parents[4] / "contracts" / "events"


def validate(payload: dict[str, Any]) -> None:
    name = f"{payload['type']}.v{payload['version']}.json"
    schema = json.loads((CONTRACTS / name).read_text(encoding="utf-8"))
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(payload)


async def test_events_match_contracts(shop: Any, admin_db: asyncpg.Connection) -> None:
    customer, payment = uuid7(), uuid7()
    await shop.pay(customer, payment)
    await shop.pay(customer, uuid7())
    await shop.redeem((await shop.redemption_token(customer)).json()["token"])
    await shop.refund(payment)
    rows = await admin_db.fetch(
        "SELECT payload FROM outbox WHERE tenant_id = $1 ORDER BY id", shop.tenant_id
    )
    payloads = [json.loads(row["payload"]) for row in rows]
    assert {item["type"] for item in payloads} == {
        "stamp.granted",
        "reward.unlocked",
        "reward.redeemed",
        "points.reversed",
    }
    for payload in payloads:
        validate(payload)
    incoming = {"payment_id": str(payment), "customer_id": str(customer), "amount_cents": 1}
    validate(shop.event("payment.matched", incoming | {"currency": "PEN"}).model_dump(mode="json"))
    validate(shop.event("payment.refunded", {"payment_id": str(payment)}).model_dump(mode="json"))


async def test_outbox_survives_pubsub_outage(
    database: Any, shop: Any, admin_db: asyncpg.Connection
) -> None:
    await shop.pay(uuid7(), uuid7())
    pending = "SELECT count(*) FROM outbox WHERE published_at IS NULL"
    before = await admin_db.fetchval(pending)
    engine = make_engine(database.url("publisher"), 2)
    received = []

    def broken(_: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    def healthy(request: httpx.Request) -> httpx.Response:
        received.append(json.loads(request.content))
        return httpx.Response(200, json={"messageIds": ["1"]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(broken)) as client:
        down = PubSubPublisher(client, "p", use_metadata_token=False)
        assert await publish_pending(engine, down) == 0
    assert await admin_db.fetchval(pending) == before
    assert await outbox_age_seconds(engine) > 0
    async with httpx.AsyncClient(transport=httpx.MockTransport(healthy)) as client:
        up = PubSubPublisher(client, "p", use_metadata_token=False)
        while await publish_pending(engine, up):
            pass
    await engine.dispose()
    assert await admin_db.fetchval(pending) == 0
    assert len(received) == before


async def test_reconcile_detects_a_difference(
    database: Any, shop: Any, admin_db: asyncpg.Connection
) -> None:
    customer = uuid7()
    await shop.pay(customer, uuid7())
    engine = make_engine(database.url("auditor"), 1)
    assert await find_mismatches(engine) == []
    change = "UPDATE loyalty_account SET balance = balance + $2 WHERE customer_id = $1"
    await admin_db.execute(change, customer, 5)
    try:
        assert [tenant for _, tenant in await find_mismatches(engine)] == [shop.tenant_id]
    finally:
        await admin_db.execute(change, customer, -5)
        await engine.dispose()


async def test_cleanup_removes_only_what_expired(
    database: Any, admin_db: asyncpg.Connection
) -> None:
    await assert_retention(admin_db, database.url("worker"), PURGE)
