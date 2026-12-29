import json
from pathlib import Path
from typing import Any

import asyncpg
import httpx
from identity.adapters.external.human_check import TurnstileCheck
from identity.cleanup import STATEMENTS
from identity_testing import auth, random_phone
from jsonschema import Draft202012Validator, FormatChecker
from platform_testing import assert_retention
from service_kit.db import make_engine
from service_kit.messaging import PubSubPublisher, publish_pending
from service_kit.retention import purge_in_batches

CONTRACTS = Path(__file__).parents[4] / "contracts" / "events"


async def test_events_match_contracts_without_personal_data(
    api: Any, shop: Any, database: Any, admin_db: asyncpg.Connection
) -> None:
    phone = random_phone()
    session = await api.customer(phone, shop.branch["public_code"])
    tenant = (await api.get("/business", shop.owner))["id"]
    consent = {"tenant_id": tenant, "granted": True, "policy_version": "1"}
    url = "/v1/me/consents/marketing"
    for _ in range(2):
        await api.client.put(url, json=consent, headers=auth(session))
    await api.ok("/me/erase", await api.request_otp(phone), session)
    rows = await admin_db.fetch(
        "SELECT payload FROM outbox WHERE tenant_id = $1::text::uuid ORDER BY id", tenant
    )
    payloads = [json.loads(row["payload"]) for row in rows]
    assert [item["type"] for item in payloads] == [
        "tenant.created",
        "customer.registered",
        "consent.changed",
        "customer.erased",
    ]
    assert [item["aggregate_version"] for item in payloads] == [1, 1, 2, 3]
    for payload in payloads:
        schema = json.loads((CONTRACTS / f"{payload['type']}.v1.json").read_text(encoding="utf-8"))
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(payload)
        assert phone not in json.dumps(payload)

    engine = make_engine(database.url("publisher"), 1)
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={}))
    async with httpx.AsyncClient(transport=transport) as client:
        publisher = PubSubPublisher(client, "p", use_metadata_token=False)
        while await publish_pending(engine, publisher):
            pass
    await engine.dispose()
    pending = "SELECT count(*) FROM outbox WHERE published_at IS NULL"
    assert await admin_db.fetchval(pending) == 0


async def test_cleanup_keeps_live_sessions(
    api: Any, shop: Any, database: Any, admin_db: asyncpg.Connection
) -> None:
    otp = await api.request_otp(random_phone())
    await admin_db.execute(
        "UPDATE challenge SET expires_at = now() - interval '2 days' WHERE id = $1::text::uuid",
        otp["challenge_id"],
    )
    engine = make_engine(database.url("auth"), 1)
    assert await purge_in_batches(engine, STATEMENTS) == 1
    await engine.dispose()
    await api.ok("/auth/refresh", {"refresh_token": shop.owner["refresh_token"]})


async def test_turnstile_fails_closed() -> None:
    answers = {"ok": {"success": True}, "no": {"success": False}}

    def respond(request: httpx.Request) -> httpx.Response:
        for token, answer in answers.items():
            if f"response={token}" in request.content.decode():
                return httpx.Response(200, json=answer)
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        check = TurnstileCheck(client, "s")
        assert [await check.passes(item, "1.1.1.1") for item in ("ok", "no", "x")] == [
            True,
            False,
            False,
        ]


async def test_cleanup_removes_only_what_expired(
    database: Any, admin_db: asyncpg.Connection
) -> None:
    await assert_retention(admin_db, database.url("auth"), STATEMENTS)
