import asyncio
import base64
from io import BytesIO
from typing import Any
from uuid import UUID, uuid7

import asyncpg
import pytest
from PIL import Image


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


async def test_each_business_chooses_its_card_design(shop: Any) -> None:
    customer = uuid7()
    await shop.stamp(customer)
    headers = shop.headers("admin")
    url = f"/v1/programs/{shop.program_id}"

    async def seen() -> Any:
        cards = await shop.client.get("/v1/me/cards", headers=shop.customer(customer))
        return cards.json()[0]["design"]

    plain = {"icon": "rubro", "phrase": ""}
    assert await seen() == {"shape": "chip", "color": "magenta", "finish": "holo"} | plain
    body: dict[str, Any] = {
        "name": "Cliente frecuente",
        "rule": {"kind": "STAMPS", "max_earnings_per_day": 50},
        "version": 1,
    }
    design = {"shape": "leaf", "color": "lime", "finish": "waves"}
    design |= {"icon": "paw", "phrase": "Gracias por volver"}
    changed = await shop.client.put(url, headers=headers, json=body | {"design": design})
    assert changed.status_code == 200, changed.text
    assert changed.json()["design"] == design
    assert await seen() == design
    kept = await shop.client.put(url, headers=headers, json=body | {"version": 2})
    assert kept.json()["design"] == design
    for wrong in (
        {"shape": "star"},
        {"color": "red;}"},
        {"finish": ""},
        {"css": "x"},
        {"icon": "x"},
        {"phrase": "a" * 41},
        {"phrase": "a\nb"},
    ):
        invalid = body | {"version": 3, "design": design | wrong}
        assert (await shop.client.put(url, headers=headers, json=invalid)).status_code == 422
    assert await seen() == design


def picture(kind: str = "PNG", size: tuple[int, int] = (400, 100), **extra: Any) -> str:
    output = BytesIO()
    Image.new("RGB", size, "red").save(output, kind, **extra)
    return base64.b64encode(output.getvalue()).decode()


async def test_logo_is_cleaned_and_reaches_the_customer(shop: Any, other_shop: Any) -> None:
    customer = uuid7()
    await shop.stamp(customer)
    headers = shop.headers("admin")

    async def seen() -> Any:
        cards = await shop.client.get("/v1/me/cards", headers=shop.customer(customer))
        return cards.json()[0]["logo_id"]

    assert await seen() is None
    exif = Image.Exif()
    exif[0x010E] = "dato-privado"
    body = {"image": picture("JPEG", exif=exif)}
    saved = await shop.client.put("/v1/card-logo", headers=headers, json=body)
    assert saved.status_code == 200, saved.text
    logo_id = saved.json()["logo_id"]
    assert await seen() == logo_id
    served = await shop.client.get(f"/v1/public/logos/{logo_id}")
    assert served.headers["content-type"] == "image/webp"
    assert "immutable" in served.headers["cache-control"]
    assert b"dato-privado" not in served.content
    assert Image.open(BytesIO(served.content)).size == (256, 256)
    foreign = other_shop.headers("admin")
    assert (await shop.client.get("/v1/card-logo", headers=foreign)).json() == {"logo_id": None}
    await shop.client.delete("/v1/card-logo", headers=foreign)
    again = await shop.client.put("/v1/card-logo", headers=headers, json={"image": picture()})
    assert again.json()["logo_id"] != logo_id
    assert (await shop.client.get(f"/v1/public/logos/{logo_id}")).status_code == 404
    assert (await shop.client.delete("/v1/card-logo", headers=headers)).status_code == 204
    assert await seen() is None


@pytest.mark.parametrize(
    "image",
    [
        base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'/>").decode(),
        picture("GIF"),
        picture(size=(2049, 1)),
        picture()[:200],
        "%%%",
        "",
    ],
)
async def test_bad_logos_are_rejected(shop: Any, image: str) -> None:
    response = await shop.client.put(
        "/v1/card-logo", headers=shop.headers("admin"), json={"image": image}
    )
    assert response.status_code == 422


async def test_cashier_cannot_change_the_logo(shop: Any) -> None:
    response = await shop.client.put(
        "/v1/card-logo", headers=shop.headers("cashier"), json={"image": picture()}
    )
    assert response.status_code == 403


async def test_owner_lists_rewards(shop: Any, other_shop: Any) -> None:
    url = f"/v1/programs/{shop.program_id}/rewards"
    found = await shop.client.get(url, headers=shop.headers("admin"))
    assert len(found.json()) == 1
    assert (await shop.client.get(url, headers=other_shop.headers("admin"))).status_code == 404
