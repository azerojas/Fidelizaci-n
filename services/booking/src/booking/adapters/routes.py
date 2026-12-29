from datetime import datetime, time, timedelta
from itertools import pairwise
from typing import Annotated
from uuid import UUID, uuid7

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from service_kit.auth import MANAGERS, STAFF, Actor, Role
from service_kit.events import EventEnvelope
from service_kit.guard import Guard
from service_kit.platform import Core, CoreDep, IdempotencyKey, consumer, event_router, once
from service_kit.schemas import MAX_CENTS, Day, Input, Moment, Name, Output, Token
from sqlalchemy import text

from booking.adapters.repository import BOOKING, BookingRepository
from booking.application import bookings as use_cases
from booking.application.errors import NotFound
from booking.domain.models import LIMA, Booking, Opening, Resource, Service

guard = Guard(
    {
        "agenda:manage": MANAGERS,
        "agenda:read": STAFF,
        "bookings:attend": STAFF,
        "bookings:own": frozenset({Role.CUSTOMER}),
    }
)
router = APIRouter(prefix="/v1")


class ServiceInput(Input):
    name: Name
    duration_minutes: int = Field(ge=15, le=480, multiple_of=5)
    price_cents: int = Field(ge=0, le=MAX_CENTS)
    deposit_cents: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def deposit_within_price(self) -> ServiceInput:
        if self.deposit_cents > self.price_cents:
            raise ValueError("deposit")
        return self


class ServiceOutput(Output):
    id: UUID
    name: str
    duration_minutes: int
    price_cents: int
    deposit_cents: int


class ResourceInput(Input):
    branch_id: UUID
    name: Name
    service_ids: list[UUID] = Field(min_length=1, max_length=50)


class ResourceOutput(Output):
    id: UUID
    branch_id: UUID
    name: str
    service_ids: list[UUID]


class OpeningInput(Input):
    weekday: int = Field(ge=0, le=6)
    opens: time
    closes: time

    @model_validator(mode="after")
    def ordered(self) -> OpeningInput:
        if self.opens >= self.closes or self.opens.tzinfo or self.closes.tzinfo:
            raise ValueError("opening")
        return self


class OpeningsInput(Input):
    items: list[OpeningInput] = Field(max_length=28)

    @model_validator(mode="after")
    def separate(self) -> OpeningsInput:
        ordered = sorted(self.items, key=lambda item: (item.weekday, item.opens))
        for before, after in pairwise(ordered):
            if before.weekday == after.weekday and after.opens < before.closes:
                raise ValueError("overlap")
        return self


class CatalogInput(Input):
    branch_token: Token


class CatalogOutput(BaseModel):
    services: list[ServiceOutput]
    resources: list[ResourceOutput]


class SlotsInput(CatalogInput):
    resource_id: UUID
    service_id: UUID
    day: Day


class SlotsOutput(BaseModel):
    slots: list[datetime]


class BookingInput(CatalogInput):
    resource_id: UUID
    service_id: UUID
    starts_at: Moment


class BookingOutput(Output):
    id: UUID
    branch_id: UUID
    resource_id: UUID
    service_id: UUID
    customer_id: UUID
    starts_at: datetime
    ends_at: datetime
    status: str
    deposit_cents: int
    hold_expires_at: datetime | None


class RefundCaseOutput(Output):
    id: UUID
    booking_id: UUID
    payment_id: UUID
    amount_cents: int
    created_at: datetime


Manager = Annotated[Actor, Depends(guard("agenda:manage", 30))]
Reader = Annotated[Actor, Depends(guard("agenda:read", 60))]
Attendant = Annotated[Actor, Depends(guard("bookings:attend", 60))]
Own = Annotated[Actor, Depends(guard("bookings:own", 60))]


@router.get("/services")
async def list_services(core: CoreDep, actor: Reader) -> list[ServiceOutput]:
    async with core.tenant(BookingRepository, actor.tenant) as repo:
        found = await repo.services()
    return [ServiceOutput.model_validate(item) for item in found]


@router.post("/services", status_code=201)
async def create_service(
    body: ServiceInput, key: IdempotencyKey, core: CoreDep, actor: Manager
) -> ServiceOutput:
    async def operation(repo: BookingRepository) -> Service:
        item = Service(uuid7(), **body.model_dump())
        await repo.add_service(item)
        await repo.audit(actor.id, "service.create", item.id)
        return item

    route = "POST /services"
    return await once(
        core, BookingRepository, actor.tenant, actor, route, key, body, ServiceOutput, operation
    )


@router.delete("/services/{item_id}", status_code=204)
async def delete_service(item_id: UUID, core: CoreDep, actor: Manager) -> None:
    await retire(core, actor, "service", item_id)


@router.delete("/resources/{item_id}", status_code=204)
async def delete_resource(item_id: UUID, core: CoreDep, actor: Manager) -> None:
    await retire(core, actor, "resource", item_id)


async def retire(core: Core, actor: Actor, table: str, item_id: UUID) -> None:
    async with core.tenant(BookingRepository, actor.tenant) as repo:
        if not await repo.retire(table, item_id):
            raise NotFound
        await repo.audit(actor.id, f"{table}.retire", item_id)


@router.get("/resources")
async def list_resources(core: CoreDep, actor: Reader) -> list[ResourceOutput]:
    async with core.tenant(BookingRepository, actor.tenant) as repo:
        found = await repo.resources(actor.branch_id)
    return [ResourceOutput.model_validate(item) for item in found]


@router.post("/resources", status_code=201)
async def create_resource(
    body: ResourceInput, key: IdempotencyKey, core: CoreDep, actor: Manager
) -> ResourceOutput:
    async def operation(repo: BookingRepository) -> Resource:
        for service_id in body.service_ids:
            if await repo.service(service_id) is None:
                raise NotFound
        item = Resource(uuid7(), body.branch_id, body.name, body.service_ids)
        await repo.add_resource(item)
        await repo.audit(actor.id, "resource.create", item.id)
        return item

    route = "POST /resources"
    return await once(
        core, BookingRepository, actor.tenant, actor, route, key, body, ResourceOutput, operation
    )


@router.put("/resources/{resource_id}/openings", status_code=204)
async def put_openings(
    resource_id: UUID, body: OpeningsInput, core: CoreDep, actor: Manager
) -> None:
    async with core.tenant(BookingRepository, actor.tenant) as repo:
        await repo.lock(f"resource:{resource_id}")
        if await repo.resource(resource_id) is None:
            raise NotFound
        await repo.set_openings(resource_id, [Opening(**item.model_dump()) for item in body.items])
        await repo.audit(actor.id, "resource.openings", resource_id)


@router.get("/bookings")
async def list_bookings(day: Day, core: CoreDep, actor: Reader) -> list[BookingOutput]:
    start = datetime.combine(day, time.min, LIMA)
    async with core.tenant(BookingRepository, actor.tenant) as repo:
        found = await repo.bookings(start, start + timedelta(days=1), actor.branch_id)
    return [BookingOutput.model_validate(item) for item in found]


async def finish(core: Core, actor: Actor, booking_id: UUID, attended: bool) -> BookingOutput:
    async with core.tenant(BookingRepository, actor.tenant) as repo:
        return BookingOutput.model_validate(
            await use_cases.finish(repo, booking_id, actor.branch_id, actor.id, attended)
        )


@router.post("/bookings/{booking_id}/complete")
async def complete(booking_id: UUID, core: CoreDep, actor: Attendant) -> BookingOutput:
    return await finish(core, actor, booking_id, True)


@router.post("/bookings/{booking_id}/no-show")
async def no_show(booking_id: UUID, core: CoreDep, actor: Attendant) -> BookingOutput:
    return await finish(core, actor, booking_id, False)


@router.post("/bookings/{booking_id}/cancel")
async def cancel_by_business(booking_id: UUID, core: CoreDep, actor: Manager) -> BookingOutput:
    async with core.tenant(BookingRepository, actor.tenant) as repo:
        return BookingOutput.model_validate(
            await use_cases.cancel(repo, booking_id, None, actor.id)
        )


@router.get("/refund-cases")
async def refund_cases(core: CoreDep, actor: Manager) -> list[RefundCaseOutput]:
    async with core.tenant(BookingRepository, actor.tenant) as repo:
        found = await repo.refund_cases()
    return [RefundCaseOutput.model_validate(item) for item in found]


@router.post("/me/catalog")
async def catalog(body: CatalogInput, core: CoreDep, actor: Own) -> CatalogOutput:
    branch = core.read_branch(body.branch_token)
    async with core.tenant(BookingRepository, branch.tenant_id) as repo:
        return CatalogOutput(
            services=[ServiceOutput.model_validate(item) for item in await repo.services()],
            resources=[
                ResourceOutput.model_validate(item)
                for item in await repo.resources(branch.branch_id)
            ],
        )


@router.post("/me/slots")
async def slots(body: SlotsInput, core: CoreDep, actor: Own) -> SlotsOutput:
    branch = core.read_branch(body.branch_token)
    async with core.tenant(BookingRepository, branch.tenant_id) as repo:
        found = await use_cases.available(
            repo, branch.branch_id, body.resource_id, body.service_id, body.day
        )
    return SlotsOutput(slots=found)


@router.post("/me/bookings", status_code=201)
async def create_booking(
    body: BookingInput,
    key: IdempotencyKey,
    core: CoreDep,
    actor: Annotated[Actor, Depends(guard("bookings:own", 10))],
) -> BookingOutput:
    branch = core.read_branch(body.branch_token)

    async def operation(repo: BookingRepository) -> Booking:
        return await use_cases.create_booking(
            repo,
            branch.branch_id,
            actor.id,
            body.resource_id,
            body.service_id,
            body.starts_at,
        )

    route = "POST /me/bookings"
    return await once(
        core, BookingRepository, branch.tenant_id, actor, route, key, body, BookingOutput, operation
    )


@router.get("/me/bookings")
async def my_bookings(core: CoreDep, actor: Own) -> list[BookingOutput]:
    async with core.customer(actor.id) as connection:
        rows = await connection.execute(
            text(f"{BOOKING} WHERE customer_id = :customer ORDER BY lower(period) DESC LIMIT 50"),
            {"customer": actor.id},
        )
        return [BookingOutput.model_validate(row) for row in rows]


@router.post("/me/bookings/{booking_id}/cancel")
async def cancel_own(booking_id: UUID, core: CoreDep, actor: Own) -> BookingOutput:
    async with core.customer(actor.id) as connection:
        tenant_id = await connection.scalar(
            text("SELECT tenant_id FROM booking WHERE id = :id AND customer_id = :customer"),
            {"id": booking_id, "customer": actor.id},
        )
    if tenant_id is None:
        raise NotFound
    async with core.tenant(BookingRepository, tenant_id) as repo:
        return BookingOutput.model_validate(
            await use_cases.cancel(repo, booking_id, actor.id, actor.id)
        )


@router.post("/me/waitlist", status_code=204)
async def join_waitlist(body: SlotsInput, core: CoreDep, actor: Own) -> None:
    branch = core.read_branch(body.branch_token)
    async with core.tenant(BookingRepository, branch.tenant_id) as repo:
        await use_cases.available(
            repo, branch.branch_id, body.resource_id, body.service_id, body.day
        )
        await repo.add_waiting(actor.id, body.service_id, body.resource_id, body.day)


class MatchedData(BaseModel):
    payment_id: UUID
    amount_cents: int = Field(gt=0)
    booking_id: UUID | None = None


class RefundedData(BaseModel):
    payment_id: UUID


async def on_matched(repo: BookingRepository, event: EventEnvelope) -> str:
    data = MatchedData.model_validate(event.data)
    if data.booking_id is None:
        return "IGNORED"
    return await use_cases.payment_received(
        repo, data.booking_id, data.payment_id, data.amount_cents
    )


async def on_refunded(repo: BookingRepository, event: EventEnvelope) -> str:
    await repo.resolve_refund(RefundedData.model_validate(event.data).payment_id)
    return "REFUND_RESOLVED"


internal = event_router(
    consumer(BookingRepository, {"payment.matched": on_matched, "payment.refunded": on_refunded})
)
