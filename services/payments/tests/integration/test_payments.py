import asyncio
import base64
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import asyncpg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from payments.cleanup import STATEMENTS
from payments_testing import ORDERS, Phone, notify, source
from platform_testing import assert_protected, assert_retention, assert_rls
from service_kit.db import make_engine
from service_kit.retention import purge_in_batches


async def intent(shop: Any, customer: UUID, cents: int = 2500) -> Any:
    body = {"branch_token": shop.branch_token, "amount_cents": cents}
    return await shop.ok("POST", "/me/payment-intents", customer, body)


async def confirm(shop: Any, customer: UUID, **extra: Any) -> Any:
    review = (await shop.ok("GET", "/payments", "cashier"))[0]
    path = f"/payments/{review['id']}/confirm"
    return await shop.call("POST", path, "cashier", {"customer_id": str(customer)}, **extra)


async def matched(admin_db: asyncpg.Connection, shop: Any) -> int:
    query = "SELECT count(*) FROM outbox WHERE tenant_id=$1 AND payload->>'type'='payment.matched'"
    return int(await admin_db.fetchval(query, shop.id))


async def test_first_payment_needs_cashier_then_is_automatic(
    shop: Any, admin_db: asyncpg.Connection
) -> None:
    key = (await source(shop))["key"]
    customer = uuid7()
    await intent(shop, customer)
    assert (await notify(shop, key)).json() == {"results": ["REVIEW"]}
    review = (await shop.ok("GET", "/payments", "cashier"))[0]
    assert review["candidates"] == [str(customer)]
    assert review["payer_name"] == "Juan P. G."
    assert (await confirm(shop, customer)).json()["status"] == "MATCHED"
    created = await intent(shop, customer)
    assert (await notify(shop, key, name="JUAN PEREZ G")).json() == {"results": ["MATCHED"]}
    current = await shop.ok("GET", f"/me/payment-intents/{created['id']}", customer)
    assert current["status"] == "MATCHED"
    assert await matched(admin_db, shop) == 2


async def test_100_deliveries_create_one_payment(shop: Any, admin_db: asyncpg.Connection) -> None:
    key = (await source(shop))["key"]
    body = {"id": "repetido", "payment": {"operation": "op-1"}}
    responses = await asyncio.gather(*(notify(shop, key, **body) for _ in range(100)))
    results = [item.json()["results"][0] for item in responses]
    assert results.count("UNMATCHED") == 1 and results.count("DUPLICATE") == 99
    query = "SELECT count(*) FROM payment_event WHERE tenant_id = $1"
    assert await admin_db.fetchval(query, shop.id) == 1


async def test_two_customers_same_amount_go_to_review(shop: Any) -> None:
    key = (await source(shop))["key"]
    first, second = uuid7(), uuid7()
    await intent(shop, first)
    await notify(shop, key)
    await confirm(shop, first)
    await intent(shop, first)
    await intent(shop, second)
    assert (await notify(shop, key)).json() == {"results": ["REVIEW"]}


async def test_other_amount_or_branch_does_not_match(shop: Any, other: Any) -> None:
    key = (await source(shop))["key"]
    await intent(shop, uuid7(), 2600)
    other.id = shop.id
    await intent(other, uuid7(), 2500)
    assert (await notify(shop, key)).json() == {"results": ["UNMATCHED"]}


async def test_review_lists_each_payment_with_its_own_people(shop: Any) -> None:
    key = (await source(shop))["key"]
    first, second, third = uuid7(), uuid7(), uuid7()
    for customer, amount in ((first, 1100), (second, 1100), (third, 2200)):
        await intent(shop, customer, amount)
    for amount in ("11.00", "22.00", "33.00"):
        await notify(shop, key, amount=amount)
    review = await shop.ok("GET", "/payments", "cashier")
    people = {item["amount_cents"]: item["candidates"] for item in review}
    assert people == {1100: [str(first), str(second)], 2200: [str(third)]}
    unmatched = await shop.ok("GET", "/payments?status=UNMATCHED", "cashier")
    assert [(item["amount_cents"], item["candidates"]) for item in unmatched] == [(3300, [])]


async def test_unmatched_payment_can_be_claimed(shop: Any) -> None:
    key = (await source(shop))["key"]
    await notify(shop, key)
    customer = uuid7()
    body = {"branch_token": shop.branch_token, "amount_cents": 2500}
    assert await shop.ok("POST", "/me/payment-claims", customer, body) == {"found": True}
    pending = (await shop.ok("GET", "/payments?status=UNMATCHED", "cashier"))[0]
    assert pending["candidates"] == [str(customer)]
    path = f"/payments/{pending['id']}/confirm"
    stranger = await shop.call("POST", path, "cashier", {"customer_id": str(uuid7())})
    assert stranger.status_code == 404
    await shop.ok("POST", path, "cashier", {"customer_id": str(customer)})
    again = await shop.call("POST", path, "cashier", {"customer_id": str(customer)})
    assert again.status_code == 409


async def test_owner_sees_short_name_of_each_payer(shop: Any, other: Any) -> None:
    key = (await source(shop))["key"]
    customer = uuid7()
    await intent(shop, customer)
    await notify(shop, key)
    assert await shop.ok("GET", "/payers") == []
    await confirm(shop, customer)
    payers = [{"customer_id": str(customer), "name": "Juan P. G."}]
    assert await shop.ok("GET", "/payers") == payers
    assert await other.ok("GET", "/payers") == []
    assert (await shop.call("GET", "/payers", "cashier")).status_code == 403


async def test_shared_alias_is_disabled(shop: Any) -> None:
    key = (await source(shop))["key"]
    first, second = uuid7(), uuid7()
    for customer in (first, second):
        await intent(shop, customer)
        assert (await notify(shop, key)).json() == {"results": ["REVIEW"]}
        assert (await confirm(shop, customer)).status_code == 200
    await intent(shop, first)
    assert (await notify(shop, key)).json() == {"results": ["REVIEW"]}


async def test_stamp_without_scan_needs_three_confirmations(shop: Any) -> None:
    key = (await source(shop))["key"]
    await shop.ok("PUT", "/payment-settings", "admin", {"stamp_without_scan": True})
    customer = uuid7()
    await intent(shop, customer)
    await notify(shop, key)
    await confirm(shop, customer)
    for _ in range(2):
        assert (await notify(shop, key)).json() == {"results": ["UNMATCHED"]}
        await intent(shop, customer)
        assert (await notify(shop, key)).json() == {"results": ["MATCHED"]}
    assert (await notify(shop, key)).json() == {"results": ["MATCHED"]}


async def test_cashier_limits(shop: Any, other: Any) -> None:
    key = (await source(shop))["key"]
    customer = uuid7()
    await intent(shop, customer)
    await notify(shop, key)
    own = await confirm(shop, customer, linked_customer_id=customer)
    assert own.json()["title"] == "self_assignment"
    assert (await confirm(shop, customer, branch_id=uuid7())).status_code == 404
    review = (await shop.ok("GET", "/payments", "cashier"))[0]
    path = f"/payments/{review['id']}"
    body = {"customer_id": str(customer)}
    assert (await other.call("POST", f"{path}/confirm", "cashier", body)).status_code == 404
    assert (await other.call("POST", f"{path}/refund", "admin")).status_code == 404
    assert await other.ok("GET", "/payments", "cashier") == []


async def test_refund_is_published_once(shop: Any, admin_db: asyncpg.Connection) -> None:
    key = (await source(shop))["key"]
    await intent(shop, uuid7())
    await notify(shop, key)
    payment = (await shop.ok("GET", "/payments", "admin"))[0]
    for _ in range(2):
        result = await shop.ok("POST", f"/payments/{payment['id']}/refund")
        assert result["status"] == "REFUNDED"
    query = "SELECT count(*) FROM outbox WHERE tenant_id=$1 AND payload->>'type'='payment.refunded'"
    assert await admin_db.fetchval(query, shop.id) == 1


async def test_webhook_authentication(shop: Any) -> None:
    key = (await source(shop))["key"]
    assert (await notify(shop, "x" * 43)).status_code == 401
    assert (await notify(shop, key, secret="otra-clave-distinta")).status_code == 401
    assert (await notify(shop, key, age=600)).status_code == 401
    assert (await notify(shop, key, amount="-5")).status_code == 422
    current = (await shop.ok("GET", "/payment-sources"))[0]
    await shop.ok("DELETE", f"/payment-sources/{current['id']}")
    assert (await notify(shop, key)).status_code == 401


async def test_secondary_source_only_reconciles(shop: Any) -> None:
    main, extra = await source(shop), await source(shop, is_primary=False)
    operation = {"payment": {"operation": "op-77"}}
    assert (await notify(shop, main["key"], **operation)).json() == {"results": ["UNMATCHED"]}
    assert (await notify(shop, extra["key"], **operation)).json() == {"results": ["DUPLICATE"]}
    early = {"payment": {"operation": "op-78"}}
    assert (await notify(shop, extra["key"], **early)).json() == {"results": ["REVIEW"]}
    assert (await notify(shop, main["key"], **early)).json() == {"results": ["UNMATCHED"]}


async def test_culqi_is_checked_against_the_api(shop: Any) -> None:
    key = (await source(shop, "culqi"))["key"]
    customer = uuid7()
    created = await intent(shop, customer, 4000)
    order = {"id": "ord_test_12345", "currency_code": "PEN", "amount": 4000}
    ORDERS[order["id"]] = order | {"state": "pending", "metadata": {"intent_id": created["id"]}}
    basic = "Basic " + base64.b64encode(b"u:p").decode()
    url, event = f"/v1/webhooks/culqi/{key}", {"data": {"id": order["id"], "state": "paid"}}
    assert (await shop.client.post(url, json=event)).status_code == 401
    headers = {"Authorization": basic}
    assert (await shop.client.post(url, json=event, headers=headers)).json() == {"results": []}
    ORDERS[order["id"]]["state"] = "paid"
    first = await shop.client.post(url, json=event, headers=headers)
    second = await shop.client.post(url, json=event, headers=headers)
    assert (first.json(), second.json()) == ({"results": ["MATCHED"]}, {"results": ["DUPLICATE"]})
    unknown = await shop.client.post(url, json={"data": {"id": "ord_no_existe"}}, headers=headers)
    assert unknown.status_code == 503


async def test_android_device(shop: Any) -> None:
    code = (await source(shop, "android"))["key"]
    phone = Phone(shop, ec.generate_private_key(ec.SECP256R1()))
    assert (await phone.pair(code)).status_code == 200
    thief = Phone(shop, ec.generate_private_key(ec.SECP256R1()), phone.device_id)
    assert (await thief.pair(code)).status_code == 401
    payment = {
        "external_id": uuid7().hex,
        "wallet": "yape",
        "amount_cents": 2500,
        "occurred_at": datetime.now(UTC).isoformat(),
        "payer_name": "Ana",
    }
    request = phone.request([payment])
    url = "/v1/devices/payments"
    assert (await shop.client.post(url, **request)).json() == {"results": ["UNMATCHED"]}
    assert (await shop.client.post(url, **request)).status_code == 401
    retry = await shop.client.post(url, **phone.request([payment]))
    assert retry.json() == {"results": ["DUPLICATE"]}
    assert (await shop.client.post(url, **phone.request([payment], age=900))).status_code == 401
    assert (await shop.client.post(url, **thief.request([payment]))).status_code == 401
    before = (await shop.ok("GET", "/payment-sources", "admin"))[0]["last_seen_at"]
    signal = await shop.client.post(url, **phone.request([]))
    assert (signal.status_code, signal.json()) == (200, {"results": []})
    after = (await shop.ok("GET", "/payment-sources", "admin"))[0]["last_seen_at"]
    assert before is not None and after > before


async def test_deposit_event_creates_intent(shop: Any, admin_db: asyncpg.Connection) -> None:
    key = (await source(shop))["key"]
    customer, booking = uuid7(), uuid7()
    data = {
        "booking_id": str(booking),
        "customer_id": str(customer),
        "branch_id": str(shop.branch_id),
        "amount_cents": 2500,
        "expires_at": (datetime.now(UTC) + timedelta(minutes=10)).isoformat(),
    }
    event = shop.event("booking.deposit_requested", data)
    assert await shop.push(event) == "INTENT_CREATED"
    assert await shop.push(event) == "DUPLICATE"
    await notify(shop, key)
    await confirm(shop, customer)
    query = (
        "SELECT payload->'data'->>'booking_id' FROM outbox WHERE tenant_id = $1"
        " AND payload->>'type' = 'payment.matched'"
    )
    assert await admin_db.fetchval(query, shop.id) == str(booking)


async def test_payer_names_expire(shop: Any, database: Any, admin_db: asyncpg.Connection) -> None:
    key = (await source(shop))["key"]
    await notify(shop, key)
    row = await admin_db.fetchrow("SELECT * FROM payment_event WHERE tenant_id = $1", shop.id)
    assert b"Juan".hex() not in row["payer_name_enc"].hex()
    await admin_db.execute(
        "UPDATE payment_event SET received_at = now() - interval '31 days' WHERE tenant_id = $1",
        shop.id,
    )
    engine = make_engine(database.url("worker"), 1)
    assert await purge_in_batches(engine, STATEMENTS) >= 1
    await engine.dispose()
    query = "SELECT payer_name_enc FROM payment_event WHERE tenant_id = $1"
    assert await admin_db.fetchval(query, shop.id) is None


async def test_routes_and_tables_are_protected(app: FastAPI, client: Any, database: Any) -> None:
    await assert_protected(client, app.openapi(), public=2)
    await assert_rls(database, set())


@pytest.mark.parametrize("statement", ["DELETE FROM payment_event", "SELECT * FROM outbox"])
async def test_app_role_is_limited(database: Any, statement: str) -> None:
    connection = await database.connect("app")
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await connection.execute(statement)
    await connection.close()


async def test_cleanup_removes_only_what_expired(
    database: Any, admin_db: asyncpg.Connection
) -> None:
    await assert_retention(admin_db, database.url("worker"), STATEMENTS)


async def test_payments_without_name_or_operation_are_not_mixed_up(
    shop: Any, admin_db: asyncpg.Connection
) -> None:
    key = (await source(shop))["key"]
    for blank in (None, "", "  "):
        for _ in range(2):
            response = await notify(shop, key, payment={"name": blank, "operation": blank})
            assert response.json() == {"results": ["UNMATCHED"]}, repr(blank)
    named = "SELECT count(payer_name_hmac) FROM payment_event WHERE tenant_id = $1"
    assert await admin_db.fetchval(named, shop.id) == 0


async def test_incomplete_notifications_are_rejected(shop: Any) -> None:
    key = (await source(shop))["key"]
    assert (await notify(shop, key, id=None)).status_code == 422
    for field in ("wallet", "date", "amount"):
        assert (await notify(shop, key, payment={field: None})).status_code == 422, field
    late = await notify(shop, key, payment={"date": "0001-01-01T00:00:00+14:00"})
    assert late.status_code == 422
    url = f"/v1/webhooks/notipagos/{key}"
    for stamp in ("9" * 400, "nan", ""):
        response = await shop.client.post(url, content=b"{}", headers={"X-Timestamp": stamp})
        assert response.status_code == 401, stamp[:5]


async def test_culqi_payment_with_unknown_reference_is_not_lost(shop: Any) -> None:
    key = (await source(shop, "culqi"))["key"]
    order = {"id": f"ord_test_{uuid7().hex}", "currency_code": "PEN", "state": "paid"}
    ORDERS[str(order["id"])] = order | {"amount": 1500, "metadata": {"intent_id": "pedido-7"}}
    headers = {"Authorization": "Basic " + base64.b64encode(b"u:p").decode()}
    url, event = f"/v1/webhooks/culqi/{key}", {"data": {"id": order["id"]}}
    first = await shop.client.post(url, json=event, headers=headers)
    assert first.json() == {"results": ["UNMATCHED"]}
    ORDERS[str(order["id"])]["amount"] = 0
    assert (await shop.client.post(url, json=event, headers=headers)).status_code == 422


async def cash(shop: Any, customer: UUID, cents: int = 2500) -> Any:
    body = {"branch_token": shop.branch_token, "amount_cents": cents, "cash": True}
    return await shop.ok("POST", "/me/payment-intents", customer, body)


async def test_cash_is_stamped_once_after_the_cashier_approves(
    shop: Any, admin_db: asyncpg.Connection
) -> None:
    customer = uuid7()
    request = await cash(shop, customer)
    pending = await shop.ok("GET", "/payment-requests", "cashier")
    assert [(item["id"], item["customer_id"]) for item in pending] == [
        (request["id"], str(customer))
    ]
    assert await matched(admin_db, shop) == 0
    path = f"/payment-requests/{request['id']}/approve"
    answers = await asyncio.gather(*(shop.call("POST", path, "cashier") for _ in range(10)))
    assert sorted(item.status_code for item in answers) == [200, *[409] * 9]
    assert await matched(admin_db, shop) == 1
    assert await shop.ok("GET", "/payment-requests", "cashier") == []
    current = await shop.ok("GET", f"/me/payment-intents/{request['id']}", customer)
    assert (current["status"], current["cash"]) == ("MATCHED", True)
    paid = await shop.ok("GET", "/payments?status=MATCHED", "admin")
    assert [(item["wallet"], item["amount_cents"]) for item in paid] == [("cash", 2500)]
    refunded = await shop.ok("POST", f"/payments/{paid[0]['id']}/refund")
    assert refunded["status"] == "REFUNDED"


async def test_rejected_or_expired_cash_gives_nothing(
    shop: Any, admin_db: asyncpg.Connection
) -> None:
    customer = uuid7()
    request = await cash(shop, customer)
    path = f"/payment-requests/{request['id']}"
    assert (await shop.call("POST", f"{path}/reject", "cashier")).status_code == 204
    assert (await shop.call("POST", f"{path}/approve", "cashier")).status_code == 409
    current = await shop.ok("GET", f"/me/payment-intents/{request['id']}", customer)
    assert current["status"] == "CANCELLED"
    late = await cash(shop, customer)
    await admin_db.execute(
        "UPDATE payment_intent SET expires_at = now() - interval '1 second' WHERE id = $1",
        UUID(late["id"]),
    )
    assert await shop.ok("GET", "/payment-requests", "cashier") == []
    expired = await shop.call("POST", f"/payment-requests/{late['id']}/approve", "cashier")
    assert expired.status_code == 409
    assert await matched(admin_db, shop) == 0


async def test_only_the_last_cash_request_of_a_customer_counts(shop: Any) -> None:
    customer = uuid7()
    first = await cash(shop, customer, 1000)
    second = await cash(shop, customer, 1500)
    pending = await shop.ok("GET", "/payment-requests", "cashier")
    assert [item["id"] for item in pending] == [second["id"]]
    stale = await shop.call("POST", f"/payment-requests/{first['id']}/approve", "cashier")
    assert stale.status_code == 409


async def test_cash_and_wallet_payments_are_not_mixed_up(shop: Any) -> None:
    key = (await source(shop))["key"]
    request = await cash(shop, uuid7())
    assert (await notify(shop, key)).json() == {"results": ["UNMATCHED"]}
    pending = await shop.ok("GET", "/payments?status=UNMATCHED", "cashier")
    assert pending[0]["candidates"] == []
    assert [item["id"] for item in await shop.ok("GET", "/payment-requests", "cashier")] == [
        request["id"]
    ]


async def test_cash_limits(shop: Any, other: Any) -> None:
    customer = uuid7()
    request = await cash(shop, customer)
    path = f"/payment-requests/{request['id']}"
    own = await shop.call("POST", f"{path}/approve", "cashier", linked_customer_id=customer)
    assert own.json()["title"] == "self_assignment"
    for action in ("approve", "reject"):
        url = f"{path}/{action}"
        assert (await shop.call("POST", url, "cashier", branch_id=uuid7())).status_code == 404
        assert (await other.call("POST", url, "cashier")).status_code == 404
        assert (await shop.call("POST", url, "admin")).status_code == 403
        assert (await shop.call("POST", url, customer)).status_code == 403
    assert await other.ok("GET", "/payment-requests", "cashier") == []


async def requests(shop: Any) -> list[str]:
    return [item["id"] for item in await shop.ok("GET", "/payment-requests", "cashier")]


async def approve(shop: Any, request: Any) -> int:
    path = f"/payment-requests/{request['id']}/approve"
    return int((await shop.call("POST", path, "cashier")).status_code)


async def test_wallet_payment_without_a_reader_is_approved_by_hand(
    shop: Any, admin_db: asyncpg.Connection
) -> None:
    customer = uuid7()
    old = await intent(shop, customer, 1000)
    request = await intent(shop, customer)
    assert await requests(shop) == [request["id"]]
    path = f"/payment-requests/{request['id']}/approve"
    answers = await asyncio.gather(*(shop.call("POST", path, "cashier") for _ in range(10)))
    assert sorted(item.status_code for item in answers) == [200, *[409] * 9]
    assert await approve(shop, old) == 409
    assert await matched(admin_db, shop) == 1
    paid = await shop.ok("GET", "/payments?status=MATCHED", "admin")
    assert [(item["wallet"], item["amount_cents"]) for item in paid] == [("hand", 2500)]


async def test_late_notice_of_a_hand_approved_payment_gives_no_second_stamp(
    shop: Any, admin_db: asyncpg.Connection
) -> None:
    key = (await source(shop))["key"]
    customer = uuid7()
    assert await approve(shop, await intent(shop, customer)) == 200
    assert (await notify(shop, key)).json() == {"results": ["DUPLICATE"]}
    body = {"branch_token": shop.branch_token, "amount_cents": 2500}
    assert await shop.ok("POST", "/me/payment-claims", customer, body) == {"found": False}
    assert await matched(admin_db, shop) == 1
    assert (await notify(shop, key)).json() == {"results": ["UNMATCHED"]}


async def test_hand_approval_does_not_hide_the_payment_of_another_customer(shop: Any) -> None:
    key = (await source(shop))["key"]
    assert await approve(shop, await intent(shop, uuid7())) == 200
    other_customer = uuid7()
    await intent(shop, other_customer)
    assert (await notify(shop, key)).json() == {"results": ["REVIEW"]}
    review = await shop.ok("GET", "/payments", "cashier")
    assert review[0]["candidates"] == [str(other_customer)]


async def test_payment_that_already_arrived_is_not_approved_twice(
    shop: Any, admin_db: asyncpg.Connection
) -> None:
    key = (await source(shop))["key"]
    customer = uuid7()
    request = await intent(shop, customer)
    assert (await notify(shop, key)).json() == {"results": ["REVIEW"]}
    assert await requests(shop) == []
    assert await approve(shop, request) == 409
    assert (await confirm(shop, customer)).status_code == 200
    assert await matched(admin_db, shop) == 1


async def test_with_a_reader_the_till_waits_one_minute(
    shop: Any, admin_db: asyncpg.Connection
) -> None:
    await source(shop)
    request = await intent(shop, uuid7())
    assert await requests(shop) == []
    await admin_db.execute(
        "UPDATE payment_intent SET created_at = now() - interval '2 minutes' WHERE id = $1",
        UUID(request["id"]),
    )
    assert await requests(shop) == [request["id"]]
