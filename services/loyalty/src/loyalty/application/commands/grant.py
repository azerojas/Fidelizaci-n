from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid7

from loyalty.application.errors import (
    DailyLimitReached,
    NoActiveProgram,
    NothingToGrant,
    SelfAssignment,
    TokenAlreadyUsed,
)
from loyalty.application.ports.qr import CardToken
from loyalty.application.ports.unit_of_work import LoyaltyUnitOfWork, Movement, UnitOfWorkFactory
from loyalty.domain.entities.account import Account
from loyalty.domain.entities.program import newly_unlocked
from loyalty.domain.events import RewardUnlocked, StampGranted
from loyalty.domain.policies.day import start_of_lima_day


class Outcome(StrEnum):
    GRANTED = "GRANTED"
    DUPLICATE = "DUPLICATE"
    VOIDED = "VOIDED"
    NO_PROGRAM = "NO_PROGRAM"
    NOT_ELIGIBLE = "NOT_ELIGIBLE"
    DAILY_LIMIT = "DAILY_LIMIT"


@dataclass(frozen=True, slots=True)
class Source:
    type: str
    id: UUID
    actor_id: UUID | None = None
    reason: str | None = None
    causation_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class GrantResult:
    outcome: Outcome
    account: Account | None = None
    units: int = 0


async def grant_units(
    uow: LoyaltyUnitOfWork, customer_id: UUID, amount_cents: int | None, source: Source
) -> GrantResult:
    program = await uow.active_program()
    if program is None:
        return GrantResult(Outcome.NO_PROGRAM)
    units = program.rule.units(amount_cents)
    if units == 0:
        return GrantResult(Outcome.NOT_ELIGIBLE)
    account = await uow.open_account(customer_id, program.id)
    today = start_of_lima_day(datetime.now(UTC))
    if await uow.earnings_since(account.id, today) >= program.rule.max_earnings_per_day:
        return GrantResult(Outcome.DAILY_LIMIT, account)
    before = account.balance
    delta = account.earn(units)
    await uow.add_movement(
        Movement(account.id, "EARN", delta, source.type, source.id, source.actor_id, source.reason)
    )
    await uow.save_account(account)
    await uow.emit(
        account,
        StampGranted(
            account.id,
            customer_id,
            program.id,
            source.type,
            source.id,
            units,
            account.balance,
        ),
        source.causation_id,
    )
    for reward in newly_unlocked(await uow.rewards(program.id), before, account.balance):
        await uow.emit(
            account, RewardUnlocked(account.id, customer_id, reward.id), source.causation_id
        )
    return GrantResult(Outcome.GRANTED, account, units)


@dataclass(frozen=True, slots=True)
class PaymentMatched:
    event_id: UUID
    tenant_id: UUID
    payment_id: UUID
    customer_id: UUID
    amount_cents: int


async def grant_for_payment(uow_for: UnitOfWorkFactory, command: PaymentMatched) -> GrantResult:
    async with uow_for(command.tenant_id) as uow:
        if not await uow.claim_event("loyalty", command.event_id):
            return GrantResult(Outcome.DUPLICATE)
        await uow.lock_source("PAYMENT", command.payment_id)
        if await uow.is_voided("PAYMENT", command.payment_id):
            return GrantResult(Outcome.VOIDED)
        if await uow.earning("PAYMENT", command.payment_id) is not None:
            return GrantResult(Outcome.DUPLICATE)
        return await grant_units(
            uow,
            command.customer_id,
            command.amount_cents,
            Source("PAYMENT", command.payment_id, causation_id=command.event_id),
        )


@dataclass(frozen=True, slots=True)
class ManualStamp:
    tenant_id: UUID
    actor_id: UUID
    actor_customer_id: UUID | None
    card: CardToken
    amount_cents: int | None
    reason: str


async def grant_manual(uow: LoyaltyUnitOfWork, command: ManualStamp) -> GrantResult:
    if command.actor_customer_id == command.card.customer_id:
        raise SelfAssignment
    if not await uow.consume_token(command.card.jti, command.card.expires_at):
        raise TokenAlreadyUsed
    stamp_id = uuid7()
    result = await grant_units(
        uow,
        command.card.customer_id,
        command.amount_cents,
        Source("MANUAL", stamp_id, command.actor_id, command.reason),
    )
    match result.outcome:
        case Outcome.NO_PROGRAM:
            raise NoActiveProgram
        case Outcome.NOT_ELIGIBLE:
            raise NothingToGrant
        case Outcome.DAILY_LIMIT:
            raise DailyLimitReached
    assert result.account is not None
    await uow.audit(
        command.actor_id,
        "stamp.manual",
        stamp_id,
        {
            "account_id": str(result.account.id),
            "units": result.units,
            "amount_cents": command.amount_cents,
        },
    )
    return result
