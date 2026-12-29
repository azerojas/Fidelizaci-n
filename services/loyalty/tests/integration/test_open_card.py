import asyncio
from typing import Any
from uuid import UUID, uuid7

from loyalty_testing import access_token


def branch_token(tenant_id: UUID, audience: str = "fidelizacion-branch") -> str:
    return access_token("branch", uuid7(), tenant_id=tenant_id, aud=audience)


async def open_card(shop: Any, customer: UUID, token: str, **headers: str) -> int:
    response = await shop.client.post(
        "/v1/me/cards", headers=headers or shop.customer(customer), json={"branch_token": token}
    )
    return int(response.status_code)


async def cards(shop: Any, customer: UUID) -> Any:
    return (await shop.client.get("/v1/me/cards", headers=shop.customer(customer))).json()


async def test_scanning_opens_one_empty_card(shop: Any) -> None:
    customer, token = uuid7(), branch_token(shop.tenant_id)
    codes = await asyncio.gather(*(open_card(shop, customer, token) for _ in range(10)))
    assert set(codes) == {204}
    found = await cards(shop, customer)
    assert [(item["tenant_id"], item["balance"]) for item in found] == [(str(shop.tenant_id), 0)]
    assert [reward["name"] for reward in found[0]["rewards"]] == ["Café gratis"]


async def test_scanning_again_keeps_the_stamps(shop: Any) -> None:
    customer = uuid7()
    await shop.pay(customer, uuid7())
    assert await open_card(shop, customer, branch_token(shop.tenant_id)) == 204
    assert [item["balance"] for item in await cards(shop, customer)] == [1]


async def test_business_without_program_has_no_card(shop: Any) -> None:
    customer = uuid7()
    assert await open_card(shop, customer, branch_token(uuid7())) == 204
    assert await cards(shop, customer) == []


async def test_only_a_customer_with_a_signed_branch_opens_cards(shop: Any) -> None:
    customer, token = uuid7(), branch_token(shop.tenant_id)
    assert await open_card(shop, customer, branch_token(shop.tenant_id, "fidelizacion")) == 401
    assert await open_card(shop, customer, "x" * 60) == 401
    assert await open_card(shop, customer, token, **shop.headers("cashier")) == 403
    assert await cards(shop, customer) == []
