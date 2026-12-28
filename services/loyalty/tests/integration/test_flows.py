import asyncio
from typing import Any
from uuid import UUID, uuid7

import asyncpg


async def test_stamp_unlock_and_redeem(shop: Any, admin_db: asyncpg.Connection) -> None:
    customer = uuid7()
    assert (await shop.stamp(customer)).json()["balance"] == 1
    assert (await shop.stamp(customer)).json()["balance"] == 2
    token = (await shop.redemption_token(customer)).json()["token"]
    redeemed = await shop.redeem(token)
    assert redeemed.status_code == 201, redeemed.text
    assert redeemed.json()["balance"] == 0
    assert (await shop.redeem(token)).json()["title"] == "token_used"
    types = [
        row["type"]
        for row in await admin_db.fetch(
            "SELECT payload->>'type' AS type FROM outbox WHERE tenant_id = $1 ORDER BY id",
            shop.tenant_id,
        )
    ]
    assert types == ["stamp.granted", "stamp.granted", "reward.unlocked", "reward.redeemed"]


async def test_reward_needs_enough_balance(shop: Any) -> None:
    customer = uuid7()
    await shop.stamp(customer)
    response = await shop.redemption_token(customer)
    assert response.status_code == 409
    assert response.json()["title"] == "insufficient_balance"


async def test_idempotency_key_replays_and_rejects_other_body(shop: Any) -> None:
    customer = uuid7()
    headers = shop.headers("cashier")
    body = {"card_token": await shop.card(customer), "reason": "Pago en efectivo"}
    first, second = await asyncio.gather(
        *(shop.client.post("/v1/stamps/manual", headers=headers, json=body) for _ in range(2))
    )
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    other = await shop.client.post(
        "/v1/stamps/manual", headers=headers, json=body | {"reason": "Otro motivo"}
    )
    assert other.status_code == 409
    assert await shop.balance(customer) == 1


async def test_card_qr_is_single_use(shop: Any) -> None:
    customer = uuid7()
    body = {"card_token": await shop.card(customer), "reason": "Pago en efectivo"}
    responses = await asyncio.gather(
        *(
            shop.client.post("/v1/stamps/manual", headers=shop.headers("cashier"), json=body)
            for _ in range(5)
        )
    )
    assert sorted(item.status_code for item in responses) == [201, 409, 409, 409, 409]
    assert await shop.balance(customer) == 1


async def test_daily_limit(client: Any, shop: Any) -> None:
    limited = await type(shop)(client).setup(max_earnings_per_day=1)
    customer = uuid7()
    assert (await limited.stamp(customer)).status_code == 201
    assert (await limited.stamp(customer)).json()["title"] == "daily_limit"


async def test_100_deliveries_of_one_payment_make_one_movement(
    shop: Any, admin_db: asyncpg.Connection
) -> None:
    customer, payment = uuid7(), uuid7()
    responses = await asyncio.gather(*(shop.pay(customer, payment) for _ in range(100)))
    assert {item.status_code for item in responses} == {200}
    outcomes = [item.json()["outcome"] for item in responses]
    assert outcomes.count("GRANTED") == 1
    assert outcomes.count("DUPLICATE") == 99
    count = await admin_db.fetchval(
        "SELECT count(*) FROM loyalty_ledger WHERE source_id = $1", payment
    )
    assert count == 1
    assert await shop.balance(customer) == 1


async def test_same_event_id_is_processed_once(shop: Any) -> None:
    data = {
        "payment_id": str(uuid7()),
        "customer_id": str(uuid7()),
        "amount_cents": 1_000,
        "currency": "PEN",
    }
    event = shop.event("payment.matched", data)
    assert (await shop.push(event)).json()["outcome"] == "GRANTED"
    assert (await shop.push(event)).json()["outcome"] == "DUPLICATE"


async def test_concurrent_payments_keep_balance(shop: Any) -> None:
    customer = uuid7()
    responses = await asyncio.gather(*(shop.pay(customer, uuid7()) for _ in range(30)))
    assert all(item.json()["outcome"] == "GRANTED" for item in responses)
    assert await shop.balance(customer) == 30


async def test_concurrent_redemptions_never_overdraw(shop: Any) -> None:
    customer = uuid7()
    for _ in range(3):
        await shop.pay(customer, uuid7())
    tokens = [(await shop.redemption_token(customer)).json()["token"] for _ in range(4)]
    responses = await asyncio.gather(*(shop.redeem(token) for token in tokens))
    assert sorted(item.status_code for item in responses) == [201, 409, 409, 409]
    assert await shop.balance(customer) == 1


async def test_refund_reverses_once(shop: Any) -> None:
    customer, payment = uuid7(), uuid7()
    await shop.pay(customer, payment)
    assert (await shop.refund(payment)).json()["outcome"] == "REVERSED"
    assert (await shop.refund(payment)).json()["outcome"] == "NO_MOVEMENT"
    assert await shop.balance(customer) == 0


async def test_refund_before_match_never_grants(shop: Any) -> None:
    customer, payment = uuid7(), uuid7()
    assert (await shop.refund(payment)).json()["outcome"] == "NO_MOVEMENT"
    assert (await shop.pay(customer, payment)).json()["outcome"] == "VOIDED"
    assert await shop.balance(customer) == 0


async def test_refund_after_redemption_records_debt(shop: Any) -> None:
    customer, payments = uuid7(), [uuid7(), uuid7()]
    for payment in payments:
        await shop.pay(customer, payment)
    await shop.redeem((await shop.redemption_token(customer)).json()["token"])
    assert (await shop.refund(payments[0])).json()["outcome"] == "REVERSED"
    assert await shop.balance(customer) == 0
    debts = await shop.client.get("/v1/debts", headers=shop.headers("admin"))
    assert [debt["amount"] for debt in debts.json()] == [1]


async def test_program_update_uses_optimistic_version(shop: Any) -> None:
    body = {"name": "Nuevo", "version": 1, "rule": {"kind": "STAMPS", "stamps_per_payment": 2}}
    url = f"/v1/programs/{shop.program_id}"
    first = await shop.client.put(url, headers=shop.headers("admin"), json=body)
    assert first.json()["version"] == 2
    assert (await shop.client.put(url, headers=shop.headers("admin"), json=body)).status_code == 409


async def test_program_kind_cannot_change(shop: Any) -> None:
    body = {"name": "X", "version": 1, "rule": {"kind": "POINTS", "cents_per_point": 100}}
    response = await shop.client.put(
        f"/v1/programs/{shop.program_id}", headers=shop.headers("admin"), json=body
    )
    assert response.json()["title"] == "kind_changed"


async def test_only_one_active_program(shop: Any) -> None:
    response = await shop.client.post(
        "/v1/programs",
        headers=shop.headers("admin"),
        json={"name": "Otro", "rule": {"kind": "POINTS", "cents_per_point": 100}},
    )
    assert response.json()["title"] == "active_program_exists"


async def test_customer_sees_cards_from_several_shops(shop: Any, other_shop: Any) -> None:
    customer = uuid7()
    await shop.stamp(customer)
    await other_shop.stamp(customer)
    response = await shop.client.get("/v1/me/cards", headers=shop.customer(customer))
    tenants = {UUID(card["tenant_id"]) for card in response.json()}
    assert tenants == {shop.tenant_id, other_shop.tenant_id}
