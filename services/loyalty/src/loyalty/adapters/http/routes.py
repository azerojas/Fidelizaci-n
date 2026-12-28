import base64
import binascii
from collections.abc import Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from opentelemetry import metrics
from pydantic import BaseModel, ValidationError
from service_kit.auth import Actor
from service_kit.context import set_correlation_id
from service_kit.errors import Unprocessable
from service_kit.events import EventEnvelope
from sqlalchemy import text

from loyalty.adapters.http.schemas import (
    CardOutput,
    DebtOutput,
    EventResult,
    ManualStampInput,
    ProgramInput,
    ProgramOutput,
    ProgramUpdate,
    PushEnvelope,
    RedemptionInput,
    RedemptionOutput,
    RedemptionTokenInput,
    RewardInput,
    RewardOutput,
    StampOutput,
    TokenOutput,
)
from loyalty.adapters.http.security import Services, guard, internal_caller, services
from loyalty.adapters.messaging.consumer import handle_event
from loyalty.adapters.persistence.rules import dump_rule
from loyalty.application.commands.grant import ManualStamp, grant_manual
from loyalty.application.commands.programs import add_reward, create_program, update_program
from loyalty.application.commands.redeem import RedeemReward, redeem_reward
from loyalty.application.ports.unit_of_work import LoyaltyUnitOfWork
from loyalty.application.queries.redemption_token import issue_redemption_token
from loyalty.domain.entities.program import Program

router = APIRouter(prefix="/v1")
internal = APIRouter(prefix="/internal", dependencies=[Depends(internal_caller)])
health = APIRouter(prefix="/health", include_in_schema=False)

Deps = Annotated[Services, Depends(services)]
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=8, max_length=128, pattern="^[A-Za-z0-9_-]+$")
]
manual_stamps = metrics.get_meter("loyalty").create_counter("loyalty.stamps.manual")


async def once[T: BaseModel](
    deps: Services,
    actor: Actor,
    route: str,
    key: str,
    body: BaseModel,
    output: type[T],
    operation: Callable[[LoyaltyUnitOfWork], Awaitable[T]],
    scope: dict[str, Any] | None = None,
) -> T:
    async with deps.uow(actor.tenant) as uow:
        request = body.model_dump(mode="json") | (scope or {})
        stored = await uow.replay(actor.id, route, key, request)
        if stored is not None:
            return output.model_validate(stored)
        result = await operation(uow)
        await uow.remember(actor.id, route, key, result.model_dump(mode="json"))
        return result


def show(program: Program) -> ProgramOutput:
    return ProgramOutput.of(program, dump_rule(program.rule))


@router.get("/programs")
async def list_programs(
    deps: Deps, actor: Annotated[Actor, Depends(guard("programs:read", 60))]
) -> list[ProgramOutput]:
    async with deps.uow(actor.tenant) as uow:
        return [show(program) for program in await uow.programs()]


@router.post("/programs", status_code=201)
async def post_program(
    body: ProgramInput,
    key: IdempotencyKey,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("programs:write", 20))],
) -> ProgramOutput:
    async def operation(uow: LoyaltyUnitOfWork) -> ProgramOutput:
        return show(await create_program(uow, actor.id, body.to_data()))

    return await once(deps, actor, "POST /programs", key, body, ProgramOutput, operation)


@router.put("/programs/{program_id}")
async def put_program(
    program_id: UUID,
    body: ProgramUpdate,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("programs:write", 20))],
) -> ProgramOutput:
    async with deps.uow(actor.tenant) as uow:
        return show(await update_program(uow, actor.id, program_id, body.version, body.to_data()))


@router.post("/programs/{program_id}/rewards", status_code=201)
async def post_reward(
    program_id: UUID,
    body: RewardInput,
    key: IdempotencyKey,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("programs:write", 20))],
) -> RewardOutput:
    async def operation(uow: LoyaltyUnitOfWork) -> RewardOutput:
        return RewardOutput.model_validate(
            await add_reward(uow, actor.id, program_id, body.name, body.cost)
        )

    return await once(
        deps,
        actor,
        "POST /rewards",
        key,
        body,
        RewardOutput,
        operation,
        {"program_id": str(program_id)},
    )


@router.post("/stamps/manual", status_code=201)
async def post_manual_stamp(
    body: ManualStampInput,
    key: IdempotencyKey,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("stamps:grant", 20))],
) -> StampOutput:
    async def operation(uow: LoyaltyUnitOfWork) -> StampOutput:
        result = await grant_manual(
            uow,
            ManualStamp(
                actor.tenant,
                actor.id,
                actor.linked_customer_id,
                deps.qr.read_card(body.card_token),
                body.amount_cents,
                body.reason,
            ),
        )
        assert result.account is not None
        manual_stamps.add(1)
        return StampOutput(
            account_id=result.account.id, units=result.units, balance=result.account.balance
        )

    return await once(deps, actor, "POST /stamps/manual", key, body, StampOutput, operation)


@router.post("/redemptions", status_code=201)
async def post_redemption(
    body: RedemptionInput,
    key: IdempotencyKey,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("redemptions:create", 30))],
) -> RedemptionOutput:
    async def operation(uow: LoyaltyUnitOfWork) -> RedemptionOutput:
        return RedemptionOutput.model_validate(
            await redeem_reward(
                uow,
                RedeemReward(
                    actor.tenant,
                    actor.branch_id,
                    actor.id,
                    actor.linked_customer_id,
                    deps.qr.read_redemption(body.redemption_token),
                ),
            )
        )

    return await once(deps, actor, "POST /redemptions", key, body, RedemptionOutput, operation)


@router.get("/debts")
async def list_debts(
    deps: Deps, actor: Annotated[Actor, Depends(guard("debts:read", 60))]
) -> list[DebtOutput]:
    async with deps.uow(actor.tenant) as uow:
        return [DebtOutput.model_validate(debt) for debt in await uow.open_debts(100)]


@router.get("/me/cards")
async def my_cards(
    deps: Deps, actor: Annotated[Actor, Depends(guard("cards:own", 60))]
) -> list[CardOutput]:
    return [CardOutput.model_validate(card) for card in await deps.cards.cards(actor.id)]


@router.post("/me/card-token")
async def my_card_token(
    deps: Deps, actor: Annotated[Actor, Depends(guard("cards:own", 30))]
) -> TokenOutput:
    token, expires_at = deps.qr.issue_card(actor.id)
    return TokenOutput(token=token, expires_at=expires_at)


@router.post("/me/redemption-tokens")
async def my_redemption_token(
    body: RedemptionTokenInput,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("cards:own", 10))],
) -> TokenOutput:
    token, expires_at = await issue_redemption_token(deps.cards, deps.qr, actor.id, body.reward_id)
    return TokenOutput(token=token, expires_at=expires_at)


@internal.post("/events")
async def receive_event(body: PushEnvelope, deps: Deps) -> EventResult:
    try:
        event = EventEnvelope.model_validate_json(
            base64.b64decode(body.message.data, validate=True)
        )
        set_correlation_id(event.correlation_id)
        return EventResult(outcome=await handle_event(deps.uow, event))
    except (binascii.Error, ValidationError, ValueError) as exc:
        raise Unprocessable("Evento inválido") from exc


@health.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@health.get("/ready")
async def ready(deps: Deps) -> dict[str, str]:
    async with deps.engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    return {"status": "ok"}
