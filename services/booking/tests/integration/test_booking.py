import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import asyncpg
from booking.expire import expire_all
from booking_testing import Agenda, tomorrow
from fastapi import FastAPI
from platform_testing import assert_protected, assert_retention, assert_rls
from service_kit.db import make_engine
from service_kit.retention import PLATFORM


def paid(shop: Any, booking: Any, payment: UUID, **extra: Any) -> Any:
    data = {
        "payment_id": str(payment),
        "customer_id": booking["customer_id"],
        "amount_cents": 1000,
        "currency": "PEN",
        "booking_id": booking["id"],
    }
    return shop.event("payment.matched", data | extra)


async def overdue(admin_db: asyncpg.Connection, booking_id: str) -> None:
    await admin_db.execute(
        "UPDATE booking SET hold_expires_at = now() - interval '1 minute'"
        " WHERE id = $1::text::uuid",
        booking_id,
    )


async def expire(database: Any) -> int:
    worker, app = make_engine(database.url("worker"), 1), make_engine(database.url("app"), 1)
    count = await expire_all(worker, app)
    await worker.dispose()
    await app.dispose()
    return count


async def test_100_reservations_create_one_booking(shop: Any) -> None:
    agenda = await Agenda(shop).setup()
    responses = await asyncio.gather(*(agenda.book(uuid7()) for _ in range(100)))
    codes = [item.status_code for item in responses]
    assert codes.count(201) == 1 and codes.count(409) == 99


async def test_slots_and_overlap(shop: Any) -> None:
    agenda = await Agenda(shop).setup()
    day = agenda.body(day=tomorrow().date().isoformat())
    before = (await shop.ok("POST", "/me/slots", uuid7(), day))["slots"]
    assert (await agenda.book(uuid7())).status_code == 201
    after = (await shop.ok("POST", "/me/slots", uuid7(), day))["slots"]
    assert len(before) - len(after) == 3
    assert (await agenda.book(uuid7(), tomorrow(10, 15))).status_code == 409
    assert (await agenda.book(uuid7(), tomorrow(10, 30))).status_code == 201
    assert (await agenda.book(uuid7(), tomorrow(20))).status_code == 422
    assert (await agenda.book(uuid7(), datetime.now(UTC) - timedelta(1))).status_code == 422


async def test_deposit_confirms(shop: Any) -> None:
    agenda = await Agenda(shop).setup(deposit=1000)
    customer = uuid7()
    booking = (await agenda.book(customer)).json()
    assert booking["status"] == "PENDING_PAYMENT"
    event = paid(shop, booking, uuid7())
    assert await shop.push(event) == "CONFIRMED"
    assert await shop.push(event) == "DUPLICATE"
    assert (await shop.ok("GET", "/me/bookings", customer))[0]["status"] == "CONFIRMED"


async def test_expired_hold_frees_slot_and_late_payment_is_refunded(
    shop: Any, database: Any, admin_db: asyncpg.Connection
) -> None:
    agenda = await Agenda(shop).setup(deposit=1000)
    first = (await agenda.book(uuid7())).json()
    await overdue(admin_db, first["id"])
    second = await agenda.book(uuid7())
    assert second.status_code == 201
    payment = uuid7()
    assert await shop.push(paid(shop, first, payment)) == "REFUND_CASE"
    cases = await shop.ok("GET", "/refund-cases")
    assert [item["payment_id"] for item in cases] == [str(payment)]
    await shop.push(shop.event("payment.refunded", {"payment_id": str(payment)}))
    assert await shop.ok("GET", "/refund-cases") == []
    await overdue(admin_db, second.json()["id"])
    assert await expire(database) >= 1


async def test_late_payment_recovers_free_slot(
    shop: Any, database: Any, admin_db: asyncpg.Connection
) -> None:
    agenda = await Agenda(shop).setup(deposit=1000)
    booking = (await agenda.book(uuid7())).json()
    await overdue(admin_db, booking["id"])
    await expire(database)
    assert await shop.push(paid(shop, booking, uuid7())) == "CONFIRMED"
    assert await shop.push(paid(shop, booking, uuid7())) == "REFUND_CASE"


async def test_cancel_offers_slot_to_waitlist(shop: Any, admin_db: asyncpg.Connection) -> None:
    agenda = await Agenda(shop).setup()
    customer, waiting = uuid7(), uuid7()
    booking = (await agenda.book(customer)).json()
    day = agenda.body(day=tomorrow().date().isoformat())
    await shop.ok("POST", "/me/waitlist", waiting, day)
    path = f"/me/bookings/{booking['id']}/cancel"
    assert (await shop.call("POST", path, uuid7())).status_code == 404
    assert (await shop.ok("POST", path, customer))["status"] == "CANCELLED"
    assert (await shop.call("POST", path, customer)).status_code == 409
    query = (
        "SELECT payload->'data'->>'customer_id' FROM outbox WHERE tenant_id = $1"
        " AND payload->>'type' = 'waitlist.offered'"
    )
    assert await admin_db.fetchval(query, shop.id) == str(waiting)


async def test_attendance(shop: Any, admin_db: asyncpg.Connection) -> None:
    agenda = await Agenda(shop).setup()
    booking = (await agenda.book(uuid7())).json()
    path = f"/bookings/{booking['id']}/complete"
    assert (await shop.call("POST", path, "cashier")).status_code == 409
    await admin_db.execute(
        "UPDATE booking SET period = tstzrange(now() - interval '1 hour', now())"
        " WHERE id = $1::text::uuid",
        booking["id"],
    )
    assert (await shop.call("POST", path, "cashier", branch_id=uuid7())).status_code == 404
    assert (await shop.ok("POST", path, "cashier"))["status"] == "COMPLETED"


async def test_customer_booking_cap(shop: Any) -> None:
    agenda = await Agenda(shop).setup()
    customer = uuid7()
    hours = [agenda.book(customer, tomorrow(9 + index)) for index in range(8)]
    codes = [item.status_code for item in await asyncio.gather(*hours)]
    assert codes.count(201) == 5 and codes.count(409) == 3


async def test_other_business_is_isolated(shop: Any, other: Any) -> None:
    agenda = await Agenda(shop).setup()
    booking = (await agenda.book(uuid7())).json()
    for path in (f"/bookings/{booking['id']}/cancel", f"/bookings/{booking['id']}/no-show"):
        assert (await other.call("POST", path)).status_code == 404
    assert (await other.call("DELETE", f"/services/{agenda.service_id}")).status_code == 404
    path = f"/resources/{agenda.resource_id}/openings"
    assert (await other.call("PUT", path, "admin", {"items": []})).status_code == 404
    day = tomorrow().date().isoformat()
    assert await other.ok("GET", f"/bookings?day={day}") == []
    foreign = agenda.body(day=day) | {"branch_token": other.branch_token}
    assert (await other.call("POST", "/me/slots", uuid7(), foreign)).status_code == 404


async def test_routes_and_tables_are_protected(app: FastAPI, client: Any, database: Any) -> None:
    await assert_protected(client, app.openapi(), public=0)
    await assert_rls(database, set())


async def test_cleanup_removes_only_what_expired(
    database: Any, admin_db: asyncpg.Connection
) -> None:
    await assert_retention(admin_db, database.url("worker"), PLATFORM)


async def test_openings_cannot_overlap(shop: Any) -> None:
    agenda = await Agenda(shop).setup()
    path = f"/resources/{agenda.resource_id}/openings"

    async def save(*hours: tuple[int, str, str]) -> int:
        items = [{"weekday": day, "opens": start, "closes": end} for day, start, end in hours]
        response = await shop.call("PUT", path, "admin", {"items": items})
        return int(response.status_code)

    assert await save((0, "09:00", "13:00"), (0, "09:00", "18:00")) == 422
    assert await save((0, "14:00", "18:00"), (0, "09:00", "14:30")) == 422
    assert await save((0, "09:00", "13:00"), (0, "13:00", "18:00"), (1, "09:00", "13:00")) == 204


async def test_impossible_values_are_rejected(shop: Any) -> None:
    agenda = await Agenda(shop).setup()
    service = {"name": "Corte\x00", "duration_minutes": 30, "price_cents": 1000}
    assert (await shop.call("POST", "/services", "admin", service)).status_code == 422
    for moment in ("9999-12-31T23:59:59-05:00", "0001-01-01T00:00:00+14:00"):
        body = agenda.body(starts_at=moment)
        assert (await shop.call("POST", "/me/bookings", uuid7(), body)).status_code == 422
    for day in ("9999-12-31", "0001-01-01"):
        assert (await shop.call("GET", f"/bookings?day={day}", "admin")).status_code == 422
