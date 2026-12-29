import asyncio
from functools import partial
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from opentelemetry import metrics
from service_kit.auth import Actor
from service_kit.platform import IdempotencyKey, event_router

from loyalty.adapters.external.images import clean_logo
from loyalty.adapters.http.schemas import (
    CardOutput,
    DebtOutput,
    LogoInput,
    LogoOutput,
    ManualStampInput,
    OpenCardInput,
    ProgramInput,
    ProgramOutput,
    ProgramUpdate,
    RedemptionInput,
    RedemptionOutput,
    RedemptionTokenInput,
    RewardInput,
    RewardOutput,
    StampOutput,
    TokenOutput,
)
from loyalty.adapters.http.security import Services, guard, once, services
from loyalty.adapters.messaging.consumer import handle_event
from loyalty.adapters.persistence.rules import dump_rule
from loyalty.application.commands.grant import ManualStamp, grant_manual
from loyalty.application.commands.open_card import open_card
from loyalty.application.commands.programs import (
    add_reward,
    create_program,
    remove_logo,
    set_logo,
    update_program,
)
from loyalty.application.commands.redeem import RedeemReward, redeem_reward
from loyalty.application.errors import DebtNotFound, LogoNotFound, ProgramNotFound
from loyalty.application.ports.unit_of_work import LoyaltyUnitOfWork
from loyalty.application.queries.redemption_token import issue_redemption_token
from loyalty.domain.entities.program import Program

router = APIRouter(prefix="/v1")

Deps = Annotated[Services, Depends(services)]
manual_stamps = metrics.get_meter("loyalty").create_counter("loyalty.stamps.manual")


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

    return await once(
        deps.uow(actor.tenant), actor, "POST /programs", key, body, ProgramOutput, operation
    )


@router.put("/programs/{program_id}")
async def put_program(
    program_id: UUID,
    body: ProgramUpdate,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("programs:write", 20))],
) -> ProgramOutput:
    async with deps.uow(actor.tenant) as uow:
        return show(await update_program(uow, actor.id, program_id, body.version, body.to_data()))


@router.get("/programs/{program_id}/rewards")
async def list_rewards(
    program_id: UUID, deps: Deps, actor: Annotated[Actor, Depends(guard("programs:read", 60))]
) -> list[RewardOutput]:
    async with deps.uow(actor.tenant) as uow:
        if program_id not in {program.id for program in await uow.programs()}:
            raise ProgramNotFound
        return [RewardOutput.model_validate(item) for item in await uow.rewards(program_id)]


@router.get("/card-logo")
async def get_logo(
    deps: Deps, actor: Annotated[Actor, Depends(guard("programs:read", 60))]
) -> LogoOutput:
    async with deps.uow(actor.tenant) as uow:
        return LogoOutput(logo_id=await uow.logo_id())


@router.put("/card-logo")
async def put_logo(
    body: LogoInput, deps: Deps, actor: Annotated[Actor, Depends(guard("logo:write", 10))]
) -> LogoOutput:
    content = await asyncio.to_thread(clean_logo, body.image)
    async with deps.uow(actor.tenant) as uow:
        return LogoOutput(logo_id=await set_logo(uow, actor.id, content))


@router.delete("/card-logo", status_code=204)
async def delete_logo(
    deps: Deps, actor: Annotated[Actor, Depends(guard("logo:write", 10))]
) -> None:
    async with deps.uow(actor.tenant) as uow:
        await remove_logo(uow, actor.id)


@router.get("/public/logos/{logo_id}", response_class=Response)
async def public_logo(logo_id: UUID, deps: Deps) -> Response:
    content = await deps.cards.logo(logo_id)
    if content is None:
        raise LogoNotFound
    headers = {
        "Cache-Control": "public, max-age=31536000, immutable",
        "X-Content-Type-Options": "nosniff",
    }
    return Response(content, media_type="image/webp", headers=headers)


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
        deps.uow(actor.tenant),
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

    return await once(
        deps.uow(actor.tenant), actor, "POST /stamps/manual", key, body, StampOutput, operation
    )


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

    return await once(
        deps.uow(actor.tenant), actor, "POST /redemptions", key, body, RedemptionOutput, operation
    )


@router.get("/debts")
async def list_debts(
    deps: Deps, actor: Annotated[Actor, Depends(guard("debts:read", 60))]
) -> list[DebtOutput]:
    async with deps.uow(actor.tenant) as uow:
        return [DebtOutput.model_validate(debt) for debt in await uow.open_debts(100)]


@router.post("/debts/{debt_id}/resolve", status_code=204)
async def resolve_debt(
    debt_id: UUID, deps: Deps, actor: Annotated[Actor, Depends(guard("debts:read", 30))]
) -> None:
    async with deps.uow(actor.tenant) as uow:
        if not await uow.resolve_debt(debt_id):
            raise DebtNotFound
        await uow.audit(actor.id, "debt.resolve", debt_id, {})


@router.get("/me/cards")
async def my_cards(
    deps: Deps, actor: Annotated[Actor, Depends(guard("cards:own", 60))]
) -> list[CardOutput]:
    return [CardOutput.model_validate(card) for card in await deps.cards.cards(actor.id)]


@router.post("/me/cards", status_code=204)
async def post_my_card(
    body: OpenCardInput, deps: Deps, actor: Annotated[Actor, Depends(guard("cards:own", 20))]
) -> None:
    async with deps.uow(deps.read_branch(body.branch_token).tenant_id) as uow:
        await open_card(uow, actor.id)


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


internal = event_router(lambda request: partial(handle_event, services(request).uow))
