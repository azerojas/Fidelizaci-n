from typing import Any
from uuid import uuid7

import asyncpg
import pytest
from fastapi import FastAPI
from loyalty_testing import ACCESS_PRIVATE, access_token
from platform_testing import pem_pair

TENANT_TABLES = """
SELECT c.relname, c.relrowsecurity AND c.relforcerowsecurity AS protected
FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace AND a.attname = 'tenant_id'
"""


async def test_every_route_rejects_anonymous(app: FastAPI, client: Any) -> None:
    checked = 0
    public = []
    for path, operations in app.openapi()["paths"].items():
        if path.startswith("/v1/public/"):
            public.append((path, list(operations)))
            continue
        for method in operations:
            url = path.replace("{program_id}", str(uuid7()))
            response = await client.request(method, url)
            assert response.status_code == 401, (method, path, response.text)
            assert response.headers["content-type"] == "application/problem+json"
            checked += 1
    assert checked >= 11
    assert public == [("/v1/public/logos/{logo_id}", ["get"])]


@pytest.mark.parametrize(
    ("role", "method", "path"),
    [
        ("cashier", "POST", "/v1/programs"),
        ("cashier", "GET", "/v1/debts"),
        ("admin", "POST", "/v1/stamps/manual"),
        ("admin", "POST", "/v1/redemptions"),
        ("admin", "GET", "/v1/me/cards"),
    ],
)
async def test_role_without_permission(shop: Any, role: str, method: str, path: str) -> None:
    response = await shop.client.request(method, path, headers=shop.headers(role))
    assert response.status_code == 403


async def test_customer_cannot_use_staff_routes(shop: Any) -> None:
    response = await shop.client.get("/v1/programs", headers=shop.customer(uuid7()))
    assert response.status_code == 403


async def test_foreign_program_is_not_found(shop: Any, other_shop: Any) -> None:
    update = {"name": "Robo", "version": 1, "rule": {"kind": "STAMPS"}}
    url = f"/v1/programs/{shop.program_id}"
    headers = other_shop.headers("admin")
    assert (await shop.client.put(url, headers=headers, json=update)).status_code == 404
    reward = {"name": "Robo", "cost": 1}
    response = await shop.client.post(f"{url}/rewards", headers=headers, json=reward)
    assert response.status_code == 404
    programs = await shop.client.get("/v1/programs", headers=headers)
    assert [item["id"] for item in programs.json()] == [other_shop.program_id]


async def test_foreign_redemption_and_debts(shop: Any, other_shop: Any) -> None:
    customer, payment = uuid7(), uuid7()
    await shop.pay(customer, payment)
    await shop.pay(customer, uuid7())
    token = (await shop.redemption_token(customer)).json()["token"]
    assert (await other_shop.redeem(token)).status_code == 404
    assert (await shop.redeem(token)).status_code == 201
    await shop.refund(payment)
    debts = await shop.client.get("/v1/debts", headers=other_shop.headers("admin"))
    assert debts.json() == []


async def test_foreign_customer_cannot_use_reward(shop: Any) -> None:
    owner = uuid7()
    await shop.pay(owner, uuid7())
    await shop.pay(owner, uuid7())
    assert (await shop.redemption_token(uuid7())).status_code == 404
    assert await shop.balance(uuid7()) == 0


async def test_stamping_in_one_shop_does_not_touch_the_other(shop: Any, other_shop: Any) -> None:
    customer = uuid7()
    await shop.stamp(customer)
    assert await other_shop.balance(customer) == 0


async def test_tampered_tokens_are_rejected(shop: Any) -> None:
    foreign_key, _ = pem_pair()
    tenant = {"tenant_id": shop.tenant_id}
    bad = [
        access_token("admin", uuid7(), foreign_key, **tenant),
        access_token("admin", uuid7(), ACCESS_PRIVATE, aud="otro", **tenant),
        access_token("admin", uuid7(), ACCESS_PRIVATE, iss="otro", **tenant),
        access_token("admin", uuid7(), ACCESS_PRIVATE, exp=1, **tenant),
        access_token("admin", uuid7(), ACCESS_PRIVATE),
        access_token("customer", uuid7(), ACCESS_PRIVATE, **tenant),
        access_token("root", uuid7(), ACCESS_PRIVATE, **tenant),
    ]
    for token in bad:
        response = await shop.client.get(
            "/v1/programs", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 401


async def test_qr_types_are_not_interchangeable(shop: Any) -> None:
    customer = uuid7()
    assert (await shop.redeem(await shop.card(customer))).status_code == 422


async def test_staff_cannot_stamp_own_card(shop: Any) -> None:
    customer = uuid7()
    response = await shop.stamp(customer, linked_customer_id=customer)
    assert response.json()["title"] == "self_assignment"


async def test_tenant_in_body_is_rejected(shop: Any) -> None:
    body = {"name": "X", "rule": {"kind": "STAMPS"}, "tenant_id": str(uuid7())}
    response = await shop.client.post("/v1/programs", headers=shop.headers("admin"), json=body)
    assert response.status_code == 422


async def test_internal_events_need_the_expected_account(shop: Any) -> None:
    event = shop.event("payment.refunded", {"payment_id": str(uuid7())})
    assert (await shop.push(event, email="otro@test")).status_code == 401
    response = await shop.client.post("/internal/events", headers=shop.headers("admin"), json={})
    assert response.status_code == 401


async def test_rate_limit(shop: Any) -> None:
    headers = shop.headers("admin")
    codes = []
    for _ in range(45):
        codes.append((await shop.client.post("/v1/programs", headers=headers, json={})).status_code)
    assert 429 in codes


async def test_body_limit(shop: Any) -> None:
    response = await shop.client.post(
        "/v1/programs", headers=shop.headers("admin"), content=b"x" * 70_000
    )
    assert response.status_code == 413


async def test_all_tenant_tables_force_rls(admin_db: asyncpg.Connection) -> None:
    rows = await admin_db.fetch(TENANT_TABLES)
    assert len(rows) >= 11
    assert [row["relname"] for row in rows if not row["protected"]] == []


async def test_rls_contains_unfiltered_queries(database: Any, shop: Any, other_shop: Any) -> None:
    connection = await asyncpg.connect(database.url("app").replace("+asyncpg", ""))
    try:
        assert await connection.fetchval("SELECT count(*) FROM program") == 0
        async with connection.transaction():
            await connection.execute(
                "SELECT set_config('app.tenant_id', $1, true)", str(shop.tenant_id)
            )
            rows = await connection.fetch("SELECT tenant_id FROM program")
            assert {row["tenant_id"] for row in rows} == {shop.tenant_id}
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                async with connection.transaction():
                    await connection.execute(
                        "INSERT INTO voided_source VALUES ($1, 'PAYMENT', $2)",
                        other_shop.tenant_id,
                        uuid7(),
                    )
        assert await connection.fetchval("SELECT count(*) FROM program") == 0
    finally:
        await connection.close()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE loyalty_ledger SET delta = 100",
        "DELETE FROM loyalty_ledger",
        "DELETE FROM audit_log",
        "UPDATE audit_log SET action = 'x'",
        "TRUNCATE loyalty_ledger",
        "SELECT * FROM outbox",
    ],
)
async def test_app_role_cannot_rewrite_history(database: Any, statement: str) -> None:
    connection = await asyncpg.connect(database.url("app").replace("+asyncpg", ""))
    try:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await connection.execute(statement)
    finally:
        await connection.close()


async def test_texts_with_control_characters_are_rejected(shop: Any) -> None:
    program = {"name": "Café\x00", "rule": {"kind": "STAMPS"}, "status": "PAUSED"}
    response = await shop.client.post("/v1/programs", headers=shop.headers("admin"), json=program)
    assert response.status_code == 422
    stamp = {"card_token": await shop.card(uuid7()), "reason": "Pago\x00 en efectivo"}
    headers = shop.headers("cashier")
    response = await shop.client.post("/v1/stamps/manual", headers=headers, json=stamp)
    assert response.status_code == 422
