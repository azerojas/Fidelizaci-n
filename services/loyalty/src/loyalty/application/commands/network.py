from dataclasses import dataclass, replace
from uuid import UUID, uuid7

from loyalty.application.errors import (
    AgreementExists,
    AgreementNotFound,
    BranchRequired,
    ExposureExceeded,
    SelfAssignment,
    TokenAlreadyUsed,
    VersionConflict,
)
from loyalty.application.ports.network import NetworkStore
from loyalty.application.ports.qr import NetworkToken
from loyalty.domain.errors import InsufficientBalance
from loyalty.domain.policies.network import Agreement, transfer, within_exposure


async def propose(
    store: NetworkStore, issuer_id: UUID, actor_id: UUID, agreement: Agreement
) -> Agreement:
    if agreement.receiver_id == issuer_id:
        raise AgreementNotFound
    if not await store.add_agreement(agreement):
        raise AgreementExists
    await store.audit(actor_id, "network.propose", agreement.id)
    return agreement


async def accept(
    store: NetworkStore,
    tenant_id: UUID,
    actor_id: UUID,
    agreement_id: UUID,
    version: int,
    name: str,
) -> Agreement:
    current = await store.lock_agreement(agreement_id)
    if current is None or current.receiver_id != tenant_id:
        raise AgreementNotFound
    if current.status != "PROPOSED" or current.version != version:
        raise VersionConflict
    result = replace(current, status="ACTIVE", receiver_name=name, version=version + 1)
    await store.set_agreement(result)
    await store.audit(actor_id, "network.accept", agreement_id)
    return result


async def suspend(store: NetworkStore, actor_id: UUID, agreement_id: UUID) -> Agreement:
    current = await store.lock_agreement(agreement_id)
    if current is None:
        raise AgreementNotFound
    if current.status == "SUSPENDED":
        return current
    result = replace(current, status="SUSPENDED", version=current.version + 1)
    await store.set_agreement(result)
    await store.audit(actor_id, "network.suspend", agreement_id)
    return result


async def settle(
    store: NetworkStore, tenant_id: UUID, actor_id: UUID, agreement_id: UUID, amount: int
) -> int:
    agreement = await store.lock_agreement(agreement_id)
    if agreement is None or agreement.receiver_id != tenant_id:
        raise AgreementNotFound
    outstanding = await store.outstanding(agreement_id, tenant_id)
    if amount > outstanding:
        raise ExposureExceeded
    transfer_id = uuid7()
    await store.add_transfer(transfer_id, agreement, transfer(agreement, -amount), "SETTLEMENT")
    await store.audit(actor_id, "network.settle", transfer_id)
    return outstanding - amount


@dataclass(frozen=True, slots=True)
class NetworkRedemption:
    id: UUID
    points: int
    value_cents: int
    issuer_name: str


async def redeem_across(
    store: NetworkStore,
    tenant_id: UUID,
    branch_id: UUID | None,
    actor_id: UUID,
    actor_customer_id: UUID | None,
    token: NetworkToken,
) -> NetworkRedemption:
    if branch_id is None:
        raise BranchRequired
    if actor_customer_id == token.customer_id:
        raise SelfAssignment
    agreement = await store.lock_agreement(token.agreement_id)
    if agreement is None or agreement.receiver_id != tenant_id or agreement.status != "ACTIVE":
        raise AgreementNotFound
    if not await store.consume_token(token.jti, token.expires_at):
        raise TokenAlreadyUsed
    value = token.points * agreement.cents_per_point
    if not within_exposure(agreement, await store.outstanding(agreement.id, tenant_id), value):
        raise ExposureExceeded
    await store.act_for_issuer(agreement.issuer_id)
    account = await store.lock_account(agreement.issuer_id, token.account_id)
    if account is None or account.customer_id != token.customer_id:
        raise InsufficientBalance
    redemption_id = uuid7()
    account.redeem(token.points)
    await store.spend(account, token.points, redemption_id)
    await store.add_redemption(
        redemption_id, agreement, account.id, token.points, value, actor_id, branch_id
    )
    await store.add_transfer(redemption_id, agreement, transfer(agreement, value), "REDEMPTION")
    await store.audit(actor_id, "network.redeem", redemption_id)
    return NetworkRedemption(redemption_id, token.points, value, agreement.issuer_name)
