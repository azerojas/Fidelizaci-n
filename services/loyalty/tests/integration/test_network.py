import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import asyncpg
import pytest
from loyalty.maintenance import expire_all
from service_kit.db import make_engine


async def post(shop: Any, path: str, role: str, body: Any = None) -> Any:
    return await shop.client.post(f"/v1{path}", headers=shop.headers(role), json=body)


async def agree(issuer: Any, receiver: Any, limit: int = 1000, cents: int = 100) -> str:
    body = {
        "receiver_id": str(receiver.tenant_id),
        "issuer_name": "Emisor",
        "cents_per_point": cents,
        "exposure_limit_cents": limit,
        "terms_version": "1",
    }
    created = await post(issuer, "/network/agreements", "admin", body)
    assert created.status_code == 201, created.text
    agreement = str(created.json()["id"])
    path = f"/network/agreements/{agreement}/accept"
    accept = {"version": 1, "name": "Receptor"}
    assert (await post(issuer, path, "admin", accept)).status_code == 404
    assert (await post(receiver, path, "admin", accept)).json()["status"] == "ACTIVE"
    return agreement


async def token(shop: Any, customer: Any, agreement: str, points: int) -> Any:
    headers = shop.customer(customer)
    cards = (await shop.client.get("/v1/me/cards", headers=headers)).json()
    account = next(item for item in cards if item["tenant_id"] == str(shop.tenant_id))
    body = {"agreement_id": agreement, "account_id": account["account_id"], "points": points}
    return await shop.client.post("/v1/me/network-tokens", headers=headers, json=body)


async def earn(shop: Any, customer: Any, count: int) -> None:
    for _ in range(count):
        await shop.pay(customer, uuid7())


async def redeem(shop: Any, value: str) -> Any:
    return await post(shop, "/network/redemptions", "cashier", {"network_token": value})


async def test_cross_redemption_and_settlement(
    shop: Any, other_shop: Any, admin_db: asyncpg.Connection
) -> None:
    customer, agreement = uuid7(), await agree(shop, other_shop)
    await earn(shop, customer, 5)
    options = await shop.client.get("/v1/me/network", headers=shop.customer(customer))
    assert [item["receiver_name"] for item in options.json()] == ["Receptor"]
    qr = (await token(shop, customer, agreement, 3)).json()["token"]
    assert (await redeem(shop, qr)).status_code == 404
    done = await redeem(other_shop, qr)
    assert (done.status_code, done.json()["value_cents"]) == (201, 300)
    assert (await redeem(other_shop, qr)).json()["title"] == "token_used"
    assert await shop.balance(customer) == 2
    total = "SELECT sum(amount_cents) FROM settlement_entry WHERE agreement_id = $1::text::uuid"
    assert await admin_db.fetchval(total, agreement) == 0
    amounts = {}
    for party in (shop, other_shop):
        url = "/v1/network/agreements"
        found = await party.client.get(url, headers=party.headers("admin"))
        amounts[party.tenant_id] = found.json()[0]["outstanding_cents"]
    assert amounts == {shop.tenant_id: -300, other_shop.tenant_id: 300}
    path = f"/network/agreements/{agreement}/settlements"
    assert (await post(shop, path, "admin", {"amount_cents": 100})).status_code == 404
    assert (await post(other_shop, path, "admin", {"amount_cents": 301})).status_code == 409
    settled = await post(other_shop, path, "admin", {"amount_cents": 300})
    assert settled.json() == {"outstanding_cents": 0}


async def test_exposure_holds_under_concurrency(shop: Any, other_shop: Any) -> None:
    customer, agreement = uuid7(), await agree(shop, other_shop, limit=300)
    await earn(shop, customer, 6)
    codes = [(await token(shop, customer, agreement, 1)).json()["token"] for _ in range(6)]
    responses = await asyncio.gather(*(redeem(other_shop, code) for code in codes))
    assert sorted(item.status_code for item in responses) == [201] * 3 + [409] * 3
    assert await shop.balance(customer) == 3


async def test_suspended_agreement_blocks_but_keeps_balance(shop: Any, other_shop: Any) -> None:
    customer, agreement = uuid7(), await agree(shop, other_shop)
    await earn(shop, customer, 2)
    qr = (await token(shop, customer, agreement, 1)).json()["token"]
    await post(shop, f"/network/agreements/{agreement}/suspend", "admin")
    assert (await redeem(other_shop, qr)).status_code == 404
    assert await shop.balance(customer) == 2


async def test_points_limits_and_strangers(client: Any, shop: Any, other_shop: Any) -> None:
    customer, agreement = uuid7(), await agree(shop, other_shop)
    await earn(shop, customer, 1)
    assert (await token(shop, customer, agreement, 2)).status_code == 409
    third = await type(shop)(client).setup()
    path = f"/network/agreements/{agreement}/suspend"
    assert (await post(third, path, "admin")).status_code == 404
    listing = await client.get("/v1/network/agreements", headers=third.headers("admin"))
    assert listing.json() == []


async def test_database_rejects_unbalanced_transfer(
    shop: Any, other_shop: Any, admin_db: asyncpg.Connection
) -> None:
    agreement = await agree(shop, other_shop)
    with pytest.raises(asyncpg.CheckViolationError):
        await admin_db.execute(
            "INSERT INTO settlement_entry SELECT gen_random_uuid(), gen_random_uuid(), id,"
            " issuer_id, receiver_id, issuer_id, 5, 'REDEMPTION', now() FROM network_agreement"
            " WHERE id = $1::text::uuid",
            agreement,
        )


async def test_expiry_runs_once(client: Any, shop: Any, database: Any) -> None:
    expiring = await type(shop)(client).setup(expires_after_days=30)
    customer = uuid7()
    await earn(expiring, customer, 2)
    worker, app = make_engine(database.url("worker"), 1), make_engine(database.url("app"), 1)
    now = datetime.now(UTC)
    assert await expire_all(worker, app, now + timedelta(days=29)) == 0
    assert await expire_all(worker, app, now + timedelta(days=31)) == 1
    assert await expire_all(worker, app, now + timedelta(days=31)) == 0
    await worker.dispose()
    await app.dispose()
    assert await expiring.balance(customer) == 0


async def test_debt_can_be_resolved(shop: Any, other_shop: Any) -> None:
    customer, payment = uuid7(), uuid7()
    await shop.pay(customer, payment)
    await shop.pay(customer, uuid7())
    await shop.redeem((await shop.redemption_token(customer)).json()["token"])
    await shop.refund(payment)
    headers = shop.headers("admin")
    debt = (await shop.client.get("/v1/debts", headers=headers)).json()[0]
    path = f"/debts/{debt['id']}/resolve"
    assert (await post(other_shop, path, "admin")).status_code == 404
    assert (await post(shop, path, "admin")).status_code == 204
    assert (await shop.client.get("/v1/debts", headers=headers)).json() == []
