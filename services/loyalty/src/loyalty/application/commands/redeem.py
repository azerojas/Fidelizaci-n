from dataclasses import dataclass
from uuid import UUID, uuid7

from loyalty.application.errors import (
    BranchRequired,
    RewardNotFound,
    SelfAssignment,
    TokenAlreadyUsed,
)
from loyalty.application.ports.qr import RedemptionToken
from loyalty.application.ports.unit_of_work import LoyaltyUnitOfWork, Movement
from loyalty.domain.errors import InsufficientBalance
from loyalty.domain.events import RewardRedeemed


@dataclass(frozen=True, slots=True)
class RedeemReward:
    tenant_id: UUID
    branch_id: UUID | None
    actor_id: UUID
    actor_customer_id: UUID | None
    token: RedemptionToken


@dataclass(frozen=True, slots=True)
class Redemption:
    id: UUID
    reward_name: str
    cost: int
    balance: int


async def redeem_reward(uow: LoyaltyUnitOfWork, command: RedeemReward) -> Redemption:
    token = command.token
    if token.tenant_id != command.tenant_id:
        raise RewardNotFound
    if command.branch_id is None:
        raise BranchRequired
    if command.actor_customer_id == token.customer_id:
        raise SelfAssignment
    if not await uow.consume_token(token.jti, token.expires_at):
        raise TokenAlreadyUsed
    reward = await uow.reward(token.reward_id)
    if reward is None:
        raise RewardNotFound
    account = await uow.lock_account(token.customer_id, reward.program_id)
    if account is None:
        raise InsufficientBalance
    redemption_id = uuid7()
    delta = account.redeem(reward.cost)
    await uow.add_movement(
        Movement(account.id, "REDEEM", delta, "REDEMPTION", redemption_id, command.actor_id)
    )
    await uow.save_account(account)
    await uow.add_redemption(redemption_id, account.id, reward, command.actor_id, command.branch_id)
    await uow.audit(
        command.actor_id,
        "reward.redeem",
        redemption_id,
        {"account_id": str(account.id), "reward_id": str(reward.id), "cost": reward.cost},
    )
    await uow.emit(
        account,
        RewardRedeemed(
            account.id, token.customer_id, reward.id, redemption_id, reward.cost, account.balance
        ),
    )
    return Redemption(redemption_id, reward.name, reward.cost, account.balance)
