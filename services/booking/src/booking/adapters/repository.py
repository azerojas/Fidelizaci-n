from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid7

from service_kit.repository import SqlRepository
from sqlalchemy import Row, text
from sqlalchemy.exc import IntegrityError

from booking.domain.models import Booking, Opening, Resource, Service

BOOKING = (
    "SELECT id, branch_id, resource_id, service_id, customer_id, lower(period) AS starts_at,"
    " upper(period) AS ends_at, status, deposit_cents, hold_expires_at, payment_id, version"
    " FROM booking"
)
SERVICE = "SELECT id, name, duration_minutes, price_cents, deposit_cents FROM service"
RESOURCE = "SELECT id, branch_id, name, service_ids FROM resource"


def to_booking(row: Row[Any]) -> Booking:
    return Booking(**row._mapping)


class BookingRepository(SqlRepository):
    topic = "booking-events"

    async def add_service(self, item: Service) -> None:
        await self._run(
            "INSERT INTO service (id, tenant_id, name, duration_minutes, price_cents,"
            " deposit_cents) VALUES (:id, :tenant_id, :name, :duration, :price, :deposit)",
            id=item.id,
            name=item.name,
            duration=item.duration_minutes,
            price=item.price_cents,
            deposit=item.deposit_cents,
        )

    async def services(self) -> list[Service]:
        rows = await self._run(
            f"{SERVICE} WHERE tenant_id = :tenant_id AND active ORDER BY name, id LIMIT 200"
        )
        return [Service(**row._mapping) for row in rows]

    async def service(self, service_id: UUID) -> Service | None:
        row = (
            await self._run(
                f"{SERVICE} WHERE tenant_id = :tenant_id AND id = :id AND active", id=service_id
            )
        ).first()
        return Service(**row._mapping) if row else None

    async def retire(self, table: str, item_id: UUID) -> bool:
        assert table in ("service", "resource")
        result = await self._run(
            f"UPDATE {table} SET active = false WHERE tenant_id = :tenant_id AND id = :id",
            id=item_id,
        )
        return result.rowcount == 1

    async def add_resource(self, item: Resource) -> None:
        await self._run(
            "INSERT INTO resource (id, tenant_id, branch_id, name, service_ids)"
            " VALUES (:id, :tenant_id, :branch, :name, :services)",
            id=item.id,
            branch=item.branch_id,
            name=item.name,
            services=item.service_ids,
        )

    async def resources(self, branch_id: UUID | None) -> list[Resource]:
        rows = await self._run(
            f"{RESOURCE} WHERE tenant_id = :tenant_id AND active"
            " AND (CAST(:branch AS uuid) IS NULL OR branch_id = :branch)"
            " ORDER BY name, id LIMIT 200",
            branch=branch_id,
        )
        return [Resource(**row._mapping) for row in rows]

    async def resource(self, resource_id: UUID) -> Resource | None:
        row = (
            await self._run(
                f"{RESOURCE} WHERE tenant_id = :tenant_id AND id = :id AND active", id=resource_id
            )
        ).first()
        return Resource(**row._mapping) if row else None

    async def openings(self, resource_id: UUID) -> list[Opening]:
        rows = await self._run(
            "SELECT weekday, opens, closes FROM opening WHERE tenant_id = :tenant_id"
            " AND resource_id = :resource ORDER BY weekday, opens",
            resource=resource_id,
        )
        return [Opening(**row._mapping) for row in rows]

    async def set_openings(self, resource_id: UUID, items: list[Opening]) -> None:
        await self._run(
            "DELETE FROM opening WHERE tenant_id = :tenant_id AND resource_id = :resource",
            resource=resource_id,
        )
        for item in items:
            await self._run(
                "INSERT INTO opening (tenant_id, resource_id, weekday, opens, closes)"
                " VALUES (:tenant_id, :resource, :weekday, :opens, :closes)",
                resource=resource_id,
                weekday=item.weekday,
                opens=item.opens,
                closes=item.closes,
            )

    async def busy(
        self, resource_id: UUID, start: datetime, end: datetime
    ) -> list[tuple[datetime, datetime]]:
        rows = await self._run(
            "SELECT lower(period) AS begin, upper(period) AS finish FROM booking"
            " WHERE tenant_id = :tenant_id AND resource_id = :resource"
            " AND period && tstzrange(:start, :end) AND (status = 'CONFIRMED'"
            " OR (status = 'PENDING_PAYMENT' AND hold_expires_at > now()))",
            resource=resource_id,
            start=start,
            end=end,
        )
        return [(row.begin, row.finish) for row in rows]

    async def add_booking(self, booking: Booking) -> bool:
        try:
            async with self._connection.begin_nested():
                await self._run(
                    "INSERT INTO booking (id, tenant_id, branch_id, resource_id, service_id,"
                    " customer_id, period, status, deposit_cents, hold_expires_at, version)"
                    " VALUES (:id, :tenant_id, :branch, :resource, :service, :customer,"
                    " tstzrange(:start, :end), :status, :deposit, :hold, 1)",
                    id=booking.id,
                    branch=booking.branch_id,
                    resource=booking.resource_id,
                    service=booking.service_id,
                    customer=booking.customer_id,
                    start=booking.starts_at,
                    end=booking.ends_at,
                    status=booking.status,
                    deposit=booking.deposit_cents,
                    hold=booking.hold_expires_at,
                )
        except IntegrityError as exc:
            if "booking_no_overlap" in str(exc.orig):
                return False
            raise
        return True

    async def lock_booking(self, booking_id: UUID) -> Booking | None:
        row = (
            await self._run(
                f"{BOOKING} WHERE tenant_id = :tenant_id AND id = :id FOR UPDATE", id=booking_id
            )
        ).first()
        return to_booking(row) if row else None

    async def bookings(self, start: datetime, end: datetime, branch: UUID | None) -> list[Booking]:
        rows = await self._run(
            f"{BOOKING} WHERE tenant_id = :tenant_id AND period && tstzrange(:start, :end)"
            " AND (CAST(:branch AS uuid) IS NULL OR branch_id = :branch)"
            " ORDER BY lower(period), id LIMIT 500",
            start=start,
            end=end,
            branch=branch,
        )
        return [to_booking(row) for row in rows]

    async def set_status(
        self, booking_id: UUID, status: str, payment_id: UUID | None
    ) -> int | None:
        try:
            async with self._connection.begin_nested():
                result = await self._run(
                    "UPDATE booking SET status = :status, payment_id = :payment,"
                    " version = version + 1 WHERE tenant_id = :tenant_id AND id = :id"
                    " RETURNING version",
                    id=booking_id,
                    status=status,
                    payment=payment_id,
                )
                return int(result.scalar_one())
        except IntegrityError as exc:
            if "booking_no_overlap" in str(exc.orig):
                return None
            raise

    async def overdue(self, resource_id: UUID | None) -> list[UUID]:
        rows = await self._run(
            "SELECT id FROM booking WHERE tenant_id = :tenant_id AND status = 'PENDING_PAYMENT'"
            " AND hold_expires_at <= now()"
            " AND (CAST(:resource AS uuid) IS NULL OR resource_id = :resource)"
            " ORDER BY id LIMIT 200",
            resource=resource_id,
        )
        return [row.id for row in rows]

    async def upcoming(self, customer_id: UUID) -> int:
        result = await self._run(
            "SELECT count(*) FROM booking WHERE tenant_id = :tenant_id"
            " AND customer_id = :customer AND status IN ('PENDING_PAYMENT', 'CONFIRMED')"
            " AND upper(period) > now()",
            customer=customer_id,
        )
        return int(result.scalar_one())

    async def add_waiting(
        self, customer_id: UUID, service_id: UUID, resource_id: UUID, day: date
    ) -> None:
        await self._run(
            "INSERT INTO waitlist (id, tenant_id, customer_id, service_id, resource_id, day)"
            " VALUES (:id, :tenant_id, :customer, :service, :resource, :day)"
            " ON CONFLICT (tenant_id, customer_id, resource_id, day) DO NOTHING",
            id=uuid7(),
            customer=customer_id,
            service=service_id,
            resource=resource_id,
            day=day,
        )

    async def next_waiting(self, resource_id: UUID, day: date) -> tuple[UUID, UUID] | None:
        row = (
            await self._run(
                "UPDATE waitlist SET offered_at = now() WHERE tenant_id = :tenant_id AND id ="
                " (SELECT id FROM waitlist WHERE tenant_id = :tenant_id"
                " AND resource_id = :resource AND day = :day AND offered_at IS NULL"
                " ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING id, customer_id",
                resource=resource_id,
                day=day,
            )
        ).first()
        return (row.id, row.customer_id) if row else None

    async def add_refund_case(self, booking_id: UUID, payment_id: UUID, amount: int) -> None:
        await self._run(
            "INSERT INTO refund_case (id, tenant_id, booking_id, payment_id, amount_cents)"
            " VALUES (:id, :tenant_id, :booking, :payment, :amount)"
            " ON CONFLICT (tenant_id, payment_id) DO NOTHING",
            id=uuid7(),
            booking=booking_id,
            payment=payment_id,
            amount=amount,
        )

    async def resolve_refund(self, payment_id: UUID) -> None:
        await self._run(
            "UPDATE refund_case SET resolved_at = now() WHERE tenant_id = :tenant_id"
            " AND payment_id = :payment AND resolved_at IS NULL",
            payment=payment_id,
        )

    async def refund_cases(self) -> list[Row[Any]]:
        rows = await self._connection.execute(
            text(
                "SELECT id, booking_id, payment_id, amount_cents, created_at FROM refund_case"
                " WHERE tenant_id = :tenant AND resolved_at IS NULL ORDER BY created_at LIMIT 100"
            ),
            {"tenant": self.tenant_id},
        )
        return list(rows)
