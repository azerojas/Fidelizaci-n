from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid7

from booking.application.errors import (
    InvalidState,
    NotFound,
    SlotTaken,
    SlotUnavailable,
    TooManyBookings,
)
from booking.application.ports import Repository
from booking.domain.models import (
    HOLD,
    LIMA,
    MAX_AHEAD,
    Booking,
    Service,
    fits,
    free_slots,
)

MAX_UPCOMING = 5


async def _offer(repo: Repository, branch_id: UUID, resource_id: UUID, service_id: UUID) -> Service:
    service = await repo.service(service_id)
    resource = await repo.resource(resource_id)
    if (
        service is None
        or resource is None
        or resource.branch_id != branch_id
        or service_id not in resource.service_ids
    ):
        raise NotFound
    return service


async def available(
    repo: Repository, branch_id: UUID, resource_id: UUID, service_id: UUID, day: date
) -> list[datetime]:
    service = await _offer(repo, branch_id, resource_id, service_id)
    now = datetime.now(UTC)
    if not now.astimezone(LIMA).date() <= day <= (now + MAX_AHEAD).astimezone(LIMA).date():
        return []
    start = datetime.combine(day, datetime.min.time(), LIMA)
    busy = await repo.busy(resource_id, start, start + timedelta(days=1))
    return free_slots(
        day,
        timedelta(minutes=service.duration_minutes),
        await repo.openings(resource_id),
        busy,
        now,
    )


def _data(booking: Booking) -> dict[str, object]:
    return {
        "booking_id": booking.id,
        "customer_id": booking.customer_id,
        "branch_id": booking.branch_id,
        "starts_at": booking.starts_at.isoformat(),
    }


async def _change(
    repo: Repository, booking: Booking, status: str, event: str, payment_id: UUID | None = None
) -> Booking | None:
    version = await repo.set_status(booking.id, status, payment_id or booking.payment_id)
    if version is None:
        return None
    result = replace(
        booking, status=status, version=version, payment_id=payment_id or booking.payment_id
    )
    await repo.emit(event, booking.id, version, _data(result))
    return result


async def _release(repo: Repository, booking: Booking) -> None:
    day = booking.starts_at.astimezone(LIMA).date()
    waiting = await repo.next_waiting(booking.resource_id, day)
    if waiting is not None and booking.starts_at > datetime.now(UTC):
        waiting_id, customer_id = waiting
        data = {
            "waitlist_id": waiting_id,
            "customer_id": customer_id,
            "branch_id": booking.branch_id,
            "starts_at": booking.starts_at.isoformat(),
        }
        await repo.emit("waitlist.offered", waiting_id, 1, data)


async def expire_overdue(repo: Repository, resource_id: UUID | None = None) -> int:
    count = 0
    for booking_id in await repo.overdue(resource_id):
        booking = await repo.lock_booking(booking_id)
        if booking is not None and booking.status == "PENDING_PAYMENT":
            await _change(repo, booking, "EXPIRED", "booking.expired")
            await _release(repo, booking)
            count += 1
    return count


async def create_booking(
    repo: Repository,
    branch_id: UUID,
    customer_id: UUID,
    resource_id: UUID,
    service_id: UUID,
    starts_at: datetime,
) -> Booking:
    service = await _offer(repo, branch_id, resource_id, service_id)
    now = datetime.now(UTC)
    ends_at = starts_at + timedelta(minutes=service.duration_minutes)
    if not now < starts_at <= now + MAX_AHEAD or not fits(
        await repo.openings(resource_id), starts_at, ends_at
    ):
        raise SlotUnavailable
    await repo.lock(f"customer:{customer_id}")
    if await repo.upcoming(customer_id) >= MAX_UPCOMING:
        raise TooManyBookings
    await repo.lock(f"resource:{resource_id}")
    await expire_overdue(repo, resource_id)
    deposit = service.deposit_cents
    booking = Booking(
        uuid7(),
        branch_id,
        resource_id,
        service_id,
        customer_id,
        starts_at,
        ends_at,
        "PENDING_PAYMENT" if deposit else "CONFIRMED",
        deposit,
        now + HOLD if deposit else None,
    )
    if not await repo.add_booking(booking):
        raise SlotTaken
    if deposit and booking.hold_expires_at:
        data = {
            "booking_id": booking.id,
            "customer_id": customer_id,
            "branch_id": branch_id,
            "amount_cents": deposit,
            "expires_at": booking.hold_expires_at.isoformat(),
        }
        await repo.emit("booking.deposit_requested", booking.id, 1, data)
    else:
        await repo.emit("booking.confirmed", booking.id, 1, _data(booking))
    return booking


async def cancel(
    repo: Repository, booking_id: UUID, customer_id: UUID | None, actor_id: UUID
) -> Booking:
    booking = await repo.lock_booking(booking_id)
    if booking is None or (customer_id is not None and booking.customer_id != customer_id):
        raise NotFound
    if booking.status not in ("PENDING_PAYMENT", "CONFIRMED"):
        raise InvalidState
    if customer_id is not None and booking.starts_at <= datetime.now(UTC):
        raise InvalidState
    result = await _change(repo, booking, "CANCELLED", "booking.cancelled")
    assert result is not None
    if booking.payment_id:
        await repo.add_refund_case(booking.id, booking.payment_id, booking.deposit_cents)
    await repo.audit(actor_id, "booking.cancel", booking_id)
    await _release(repo, booking)
    return result


async def finish(
    repo: Repository, booking_id: UUID, branch_id: UUID | None, actor_id: UUID, attended: bool
) -> Booking:
    booking = await repo.lock_booking(booking_id)
    if booking is None or (branch_id is not None and booking.branch_id != branch_id):
        raise NotFound
    if booking.status != "CONFIRMED" or booking.starts_at > datetime.now(UTC):
        raise InvalidState
    status, event = (
        ("COMPLETED", "booking.completed") if attended else ("NO_SHOW", "booking.no_show")
    )
    result = await _change(repo, booking, status, event)
    assert result is not None
    await repo.audit(actor_id, event, booking_id)
    return result


async def payment_received(
    repo: Repository, booking_id: UUID, payment_id: UUID, amount: int
) -> str:
    booking = await repo.lock_booking(booking_id)
    if booking is None:
        return "IGNORED"
    if booking.payment_id == payment_id:
        return "DUPLICATE"
    if booking.payment_id is None and booking.status in ("PENDING_PAYMENT", "EXPIRED"):
        in_time = booking.status == "PENDING_PAYMENT" or booking.starts_at > datetime.now(UTC)
        if in_time and await _change(repo, booking, "CONFIRMED", "booking.confirmed", payment_id):
            return "CONFIRMED"
    await repo.add_refund_case(booking_id, payment_id, amount)
    return "REFUND_CASE"
