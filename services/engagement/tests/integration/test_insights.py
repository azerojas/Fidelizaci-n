from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import pytest
from engagement_testing import consent, pay

LINK = "https://g.page/r/CabcdEFGH/review"


async def visit(shop: Any, *days: int) -> UUID:
    customer = uuid7()
    for ago in days:
        await pay(shop, customer, moment=datetime.now(UTC) - timedelta(days=ago, minutes=5))
    return customer


async def people(shop: Any, group: str, days: int = 30) -> set[str]:
    found = await shop.ok("GET", f"/insights/customers?group={group}&days={days}")
    return {item["customer_id"] for item in found}


async def test_groups_tell_who_comes_and_who_stopped(shop: Any, other: Any) -> None:
    new = await visit(shop, 2)
    regular, steady = await visit(shop, 45, 3), await visit(shop, 10, 3)
    away, lost = await visit(shop, 50, 40), await visit(shop, 80)
    never = uuid7()
    await consent(shop, never)
    await visit(other, 1)
    result = await shop.ok("GET", "/insights")
    assert result["groups"] == {"new": 1, "regular": 2, "away": 1, "lost": 1, "never": 1}
    assert (result["came_before"], result["came_back"]) == (2, 1)
    assert await people(shop, "NEW") == {str(new)}
    assert await people(shop, "REGULAR") == {str(regular), str(steady)}
    assert await people(shop, "AWAY") == {str(away)}
    assert await people(shop, "LOST") == {str(lost)}
    assert await people(shop, "NEVER") == {str(never)}
    assert await people(shop, "LOST", 90) == set()


async def test_refunding_the_first_visit_makes_the_person_new(shop: Any) -> None:
    first, customer = uuid7(), uuid7()
    now = datetime.now(UTC)
    await pay(shop, customer, first, moment=now - timedelta(days=45))
    await pay(shop, customer, moment=now - timedelta(minutes=5))
    assert await people(shop, "REGULAR") == {str(customer)}
    await shop.push(shop.event("payment.refunded", {"payment_id": str(first)}))
    assert await people(shop, "NEW") == {str(customer)}
    weeks = (await shop.ok("GET", "/insights"))["weeks"]
    assert (weeks[-1]["new"], weeks[-1]["returning"]) == (1, 0)


async def test_weeks_count_each_person_once(shop: Any) -> None:
    await visit(shop, 0, 0)
    await visit(shop, 14, 0)
    weeks = (await shop.ok("GET", "/insights"))["weeks"]
    assert len(weeks) == 12
    assert sum(week["new"] for week in weeks) == 2
    assert (weeks[-1]["new"], weeks[-1]["returning"]) == (1, 1)
    assert weeks[-3]["new"] == 1


async def test_refunds_and_erased_people_do_not_count(shop: Any) -> None:
    payment, customer = uuid7(), uuid7()
    await pay(shop, customer, payment)
    await shop.push(shop.event("payment.refunded", {"payment_id": str(payment)}))
    assert await people(shop, "NEVER") == {str(customer)}
    await shop.push(shop.event("customer.erased", {"customer_id": str(customer)}, 5))
    result = await shop.ok("GET", "/insights")
    assert set(result["groups"].values()) == {0}


async def test_review_link_reaches_only_buyers(shop: Any, other: Any) -> None:
    branch, buyer, visitor = uuid7(), await visit(shop, 1), uuid7()
    await consent(shop, visitor)
    await shop.ok("PUT", f"/reviews/{branch}", "admin", {"url": LINK})
    mine = {"tenant_id": str(shop.id), "branch_id": str(branch), "url": LINK}
    assert await shop.ok("GET", "/me/reviews", buyer) == [mine]
    assert await shop.ok("GET", "/me/reviews", visitor) == []
    assert await other.ok("GET", "/reviews") == []
    await other.ok("DELETE", f"/reviews/{branch}")
    assert len(await shop.ok("GET", "/reviews")) == 1
    changed = "https://maps.app.goo.gl/abc123"
    await shop.ok("PUT", f"/reviews/{branch}", "admin", {"url": changed})
    assert (await shop.ok("GET", "/reviews"))[0]["url"] == changed
    await shop.ok("DELETE", f"/reviews/{branch}")
    assert await shop.ok("GET", "/me/reviews", buyer) == []


@pytest.mark.parametrize("path", ["/insights", "/insights/customers?group=NEW", "/reviews"])
async def test_cashier_cannot_read_reports(shop: Any, path: str) -> None:
    assert (await shop.call("GET", path, "cashier")).status_code == 403


async def test_invalid_review_link_and_period(shop: Any) -> None:
    body = {"url": "https://evil.example/review"}
    response = await shop.call("PUT", f"/reviews/{uuid7()}", "admin", body)
    assert (response.status_code, response.json()["title"]) == (422, "invalid_review_link")
    assert (await shop.call("GET", "/insights?days=31")).status_code == 422
