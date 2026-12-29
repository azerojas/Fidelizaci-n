from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid7

from fastapi import APIRouter, Depends
from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
    model_validator,
)
from service_kit.auth import MANAGERS, Actor, Role
from service_kit.errors import Unprocessable
from service_kit.events import EventEnvelope
from service_kit.guard import Guard
from service_kit.platform import CoreDep, IdempotencyKey, consumer, event_router, once
from service_kit.schemas import LINE, MAX_CENTS, PARAGRAPH, Input, Moment, Output
from sqlalchemy import text

from engagement.adapters.nearby import forget_position, record_position
from engagement.adapters.repository import EngagementRepository
from engagement.application.errors import (
    InvalidEndpoint,
    InvalidReviewLink,
    InvalidState,
    NearbyOnly,
    NotFound,
    OutsideHours,
)
from engagement.application.ports import Promotion
from engagement.application.promotions import record_payment
from engagement.domain.policies import (
    MAX_DAYS_AWAY,
    NEAR_RADII,
    Group,
    Segment,
    allowed_push_endpoint,
    allowed_review_url,
    estimated_lift,
    may_send,
    visible_count,
)

WEEKS = 12
guard = Guard({"promotions:manage": MANAGERS, "notices:own": frozenset({Role.CUSTOMER})})
router = APIRouter(prefix="/v1")
Own = Annotated[Actor, Depends(guard("notices:own", 60))]
Reader = Annotated[Actor, Depends(guard("promotions:manage", 60))]
Threshold = Annotated[int, Field(ge=0, le=MAX_CENTS)]
Days = Annotated[Literal[7, 30, 90], BeforeValidator(int)]


def check_threshold(segment: Segment, threshold: int) -> None:
    if segment == Segment.INACTIVE and threshold > MAX_DAYS_AWAY:
        raise ValueError("threshold")


class PromotionInput(Input):
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=60, pattern=LINE)
    ]
    body: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=3, max_length=300, pattern=PARAGRAPH),
    ]
    segment: Segment
    threshold: Threshold = 0
    use_control: bool = False
    scheduled_at: Moment | None = None

    @model_validator(mode="after")
    def reachable(self) -> PromotionInput:
        check_threshold(self.segment, self.threshold)
        return self


class PromotionOutput(Output):
    id: UUID
    title: str
    body: str
    segment: Segment
    threshold: int
    use_control: bool
    status: str
    scheduled_at: datetime


class ResultsOutput(BaseModel):
    sent: int
    converted: int
    amount_cents: int
    control: int
    control_converted: int
    estimated_lift: float | None


class CustomerOutput(Output):
    customer_id: UUID
    marketing: bool
    visits: int
    spent_cents: int
    balance: int
    last_visit_at: datetime | None


class GroupsOutput(BaseModel):
    new: int
    regular: int
    away: int
    lost: int
    never: int


class WeekOutput(Output):
    starts_on: date
    new: int
    returning: int


class InsightsOutput(BaseModel):
    groups: GroupsOutput
    came_before: int
    came_back: int
    weeks: list[WeekOutput]


class ReviewInput(Input):
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000, pattern=LINE)]


class ReviewOutput(Output):
    branch_id: UUID
    url: str


class OwnReviewOutput(ReviewOutput):
    tenant_id: UUID


class PlaceInput(Input):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)


class ZoneOutput(BaseModel):
    branch_id: UUID
    latitude: float
    longitude: float
    within_200: int | None
    within_300: int | None


class NoticeOutput(Output):
    id: UUID
    tenant_id: UUID
    kind: str
    title: str
    body: str
    created_at: datetime
    read_at: datetime | None


class SubscriptionInput(Input):
    endpoint: Annotated[str, StringConstraints(max_length=1000, pattern=LINE)]
    p256dh: Annotated[str, StringConstraints(pattern="^[A-Za-z0-9_-]{80,100}=?$")]
    auth: Annotated[str, StringConstraints(pattern="^[A-Za-z0-9_-]{20,30}={0,2}$")]


@router.get("/promotions")
async def list_promotions(core: CoreDep, actor: Reader) -> list[PromotionOutput]:
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        found = await repo.promotions()
    return [PromotionOutput.model_validate(item) for item in found]


@router.post("/promotions", status_code=201)
async def create_promotion(
    body: PromotionInput,
    key: IdempotencyKey,
    core: CoreDep,
    actor: Annotated[Actor, Depends(guard("promotions:manage", 10, 3600))],
) -> PromotionOutput:
    if body.segment == Segment.NEARBY:
        if body.scheduled_at or body.threshold not in NEAR_RADII:
            raise NearbyOnly
        if not may_send(datetime.now(UTC)):
            raise OutsideHours

    async def operation(repo: EngagementRepository) -> Promotion:
        item = Promotion(
            uuid7(),
            body.title,
            body.body,
            body.segment,
            body.threshold,
            body.use_control,
            "SCHEDULED",
            body.scheduled_at or datetime.now(UTC),
        )
        await repo.add_promotion(item)
        await repo.audit(actor.id, "promotion.create", item.id)
        return item

    route = "POST /promotions"
    return await once(
        core,
        EngagementRepository,
        actor.tenant,
        actor,
        route,
        key,
        body,
        PromotionOutput,
        operation,
    )


@router.post("/promotions/{promotion_id}/cancel", status_code=204)
async def cancel_promotion(promotion_id: UUID, core: CoreDep, actor: Reader) -> None:
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        item = await repo.lock_promotion(promotion_id)
        if item is None:
            raise NotFound
        if item.status not in ("SCHEDULED", "SENDING"):
            raise InvalidState
        await repo.set_promotion_status(promotion_id, "CANCELLED")
        await repo.audit(actor.id, "promotion.cancel", promotion_id)


@router.get("/promotions/{promotion_id}/results")
async def promotion_results(promotion_id: UUID, core: CoreDep, actor: Reader) -> ResultsOutput:
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        if await repo.lock_promotion(promotion_id) is None:
            raise NotFound
        row = await repo.results(promotion_id)
    return ResultsOutput(
        **row._mapping,
        estimated_lift=estimated_lift(row.sent, row.converted, row.control, row.control_converted),
    )


@router.get("/customers")
async def list_customers(
    core: CoreDep,
    actor: Reader,
    segment: Segment = Segment.ALL,
    threshold: Threshold = 0,
) -> list[CustomerOutput]:
    if segment == Segment.NEARBY:
        raise NearbyOnly
    try:
        check_threshold(segment, threshold)
    except ValueError as exc:
        raise Unprocessable("Son demasiados días") from exc
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        found = await repo.customers(segment, threshold)
    return [CustomerOutput.model_validate(item) for item in found]


@router.get("/insights")
async def read_insights(
    core: CoreDep, actor: Annotated[Actor, Depends(guard("promotions:manage", 30))], days: Days = 30
) -> InsightsOutput:
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        totals = await repo.group_totals(days)
        weeks = await repo.weekly_visitors(WEEKS)
    return InsightsOutput(
        groups=GroupsOutput(**{group.lower(): getattr(totals, group.lower()) for group in Group}),
        came_before=totals.came_before,
        came_back=totals.came_back,
        weeks=[WeekOutput.model_validate(item) for item in weeks],
    )


@router.get("/insights/customers")
async def list_group(
    group: Group, core: CoreDep, actor: Reader, days: Days = 30
) -> list[CustomerOutput]:
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        found = await repo.group_people(group, days)
    return [CustomerOutput.model_validate(item) for item in found]


@router.get("/reviews")
async def list_review_links(core: CoreDep, actor: Reader) -> list[ReviewOutput]:
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        found = await repo.review_links()
    return [ReviewOutput.model_validate(item) for item in found]


@router.put("/reviews/{branch_id}", status_code=204)
async def set_review_link(
    branch_id: UUID,
    body: ReviewInput,
    core: CoreDep,
    actor: Annotated[Actor, Depends(guard("promotions:manage", 20))],
) -> None:
    if not allowed_review_url(body.url):
        raise InvalidReviewLink
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        await repo.set_review_link(branch_id, body.url)
        await repo.audit(actor.id, "review_link.update", branch_id)


@router.delete("/reviews/{branch_id}", status_code=204)
async def delete_review_link(branch_id: UUID, core: CoreDep, actor: Reader) -> None:
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        await repo.delete_review_link(branch_id)
        await repo.audit(actor.id, "review_link.delete", branch_id)


@router.get("/me/reviews")
async def my_review_links(core: CoreDep, actor: Own) -> list[OwnReviewOutput]:
    async with core.customer(actor.id) as connection:
        rows = await connection.execute(
            text("SELECT tenant_id, branch_id, url FROM review_link ORDER BY tenant_id, branch_id")
        )
        return [OwnReviewOutput.model_validate(row) for row in rows]


@router.get("/nearby")
async def list_zones(core: CoreDep, actor: Reader) -> list[ZoneOutput]:
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        found = await repo.zones()
    return [
        ZoneOutput(
            branch_id=item.branch_id,
            latitude=item.latitude,
            longitude=item.longitude,
            within_200=visible_count(item.within_200),
            within_300=visible_count(item.within_300),
        )
        for item in found
    ]


@router.put("/nearby/{branch_id}", status_code=204)
async def set_zone(branch_id: UUID, body: PlaceInput, core: CoreDep, actor: Reader) -> None:
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        await repo.set_zone(branch_id, body.latitude, body.longitude)
        await repo.audit(actor.id, "zone.update", branch_id)


@router.delete("/nearby/{branch_id}", status_code=204)
async def delete_zone(branch_id: UUID, core: CoreDep, actor: Reader) -> None:
    async with core.tenant(EngagementRepository, actor.tenant) as repo:
        await repo.delete_zone(branch_id)
        await repo.audit(actor.id, "zone.delete", branch_id)


@router.put("/me/location", status_code=204)
async def set_location(
    body: PlaceInput, core: CoreDep, actor: Annotated[Actor, Depends(guard("notices:own", 10))]
) -> None:
    async with core.customer(actor.id) as connection:
        await record_position(connection, actor.id, body.latitude, body.longitude)


@router.delete("/me/location", status_code=204)
async def clear_location(core: CoreDep, actor: Own) -> None:
    async with core.customer(actor.id) as connection:
        await forget_position(connection, actor.id)


@router.get("/me/notices")
async def my_notices(core: CoreDep, actor: Own) -> list[NoticeOutput]:
    async with core.customer(actor.id) as connection:
        rows = await connection.execute(
            text(
                "SELECT id, tenant_id, kind, title, body, created_at, read_at FROM notice"
                " WHERE customer_id = :customer ORDER BY id DESC LIMIT 50"
            ),
            {"customer": actor.id},
        )
        return [NoticeOutput.model_validate(row) for row in rows]


@router.post("/me/notices/read", status_code=204)
async def read_notices(core: CoreDep, actor: Own) -> None:
    async with core.customer(actor.id) as connection:
        await connection.execute(
            text(
                "UPDATE notice SET read_at = now()"
                " WHERE customer_id = :customer AND read_at IS NULL"
            ),
            {"customer": actor.id},
        )


@router.post("/me/push-subscriptions", status_code=204)
async def subscribe(body: SubscriptionInput, core: CoreDep, actor: Own) -> None:
    if not allowed_push_endpoint(body.endpoint):
        raise InvalidEndpoint
    async with core.customer(actor.id) as connection:
        await connection.execute(
            text(
                "INSERT INTO push_subscription (id, customer_id, endpoint, p256dh, auth)"
                " VALUES (:id, :customer, :endpoint, :p256dh, :auth)"
                " ON CONFLICT (customer_id, endpoint) DO NOTHING"
            ),
            body.model_dump() | {"id": uuid7(), "customer": actor.id},
        )


@router.delete("/me/push-subscriptions", status_code=204)
async def unsubscribe(core: CoreDep, actor: Own) -> None:
    async with core.customer(actor.id) as connection:
        await connection.execute(
            text("DELETE FROM push_subscription WHERE customer_id = :customer"),
            {"customer": actor.id},
        )


class CustomerData(BaseModel):
    customer_id: UUID


class PaymentData(CustomerData):
    payment_id: UUID
    amount_cents: int


class RefundData(BaseModel):
    payment_id: UUID


class ConsentData(CustomerData):
    purpose: str
    granted: bool


class BalanceData(CustomerData):
    balance: int


NOTICES = {
    "reward.unlocked": ("Tienes un premio", "Ya puedes canjearlo desde tu tarjeta."),
    "booking.confirmed": ("Cita confirmada", "Revisa la fecha y la hora en tus citas."),
    "booking.expired": ("Tu reserva venció", "No recibimos el adelanto a tiempo."),
    "waitlist.offered": ("Se liberó un horario", "Entra a reservar antes de que se ocupe."),
}
BALANCES = (
    "stamp.granted",
    "reward.redeemed",
    "points.reversed",
    "points.expired",
    "network.redeemed",
)


async def on_matched(repo: EngagementRepository, event: EventEnvelope) -> str:
    paid = PaymentData.model_validate(event.data)
    return await record_payment(
        repo, paid.payment_id, paid.customer_id, paid.amount_cents, event.occurred_at
    )


async def on_refunded(repo: EngagementRepository, event: EventEnvelope) -> str:
    await repo.refund_payment(RefundData.model_validate(event.data).payment_id)
    return "PROCESSED"


async def on_consent(repo: EngagementRepository, event: EventEnvelope) -> str:
    consent = ConsentData.model_validate(event.data)
    save = {"MARKETING": repo.set_consent, "LOCATION": repo.set_location}.get(consent.purpose)
    if save:
        await save(consent.customer_id, consent.granted, event.aggregate_version)
    return "PROCESSED"


async def on_erased(repo: EngagementRepository, event: EventEnvelope) -> str:
    await repo.erase(CustomerData.model_validate(event.data).customer_id)
    return "PROCESSED"


async def on_balance(repo: EngagementRepository, event: EventEnvelope) -> str:
    current = BalanceData.model_validate(event.data)
    await repo.set_balance(current.customer_id, current.balance, event.aggregate_version)
    return "PROCESSED"


async def on_notice(repo: EngagementRepository, event: EventEnvelope) -> str:
    title, body = NOTICES[event.type]
    customer_id = CustomerData.model_validate(event.data).customer_id
    await repo.add_notice(customer_id, "SERVICE", title, body, None)
    return "PROCESSED"


ACTIONS = {
    "payment.matched": on_matched,
    "payment.refunded": on_refunded,
    "consent.changed": on_consent,
    "customer.erased": on_erased,
    **dict.fromkeys(BALANCES, on_balance),
    **dict.fromkeys(NOTICES, on_notice),
}
internal = event_router(consumer(EngagementRepository, ACTIONS))
