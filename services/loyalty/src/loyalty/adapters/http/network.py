from typing import Annotated
from uuid import UUID, uuid7

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from service_kit.auth import Actor
from service_kit.platform import IdempotencyKey
from service_kit.schemas import MAX_CENTS, Input, Name, Output, Token

from loyalty.adapters.http.schemas import TokenOutput
from loyalty.adapters.http.security import Services, guard, once, services
from loyalty.application.commands import network
from loyalty.application.errors import AgreementNotFound
from loyalty.application.ports.network import NetworkStore
from loyalty.domain.errors import InsufficientBalance
from loyalty.domain.policies.network import Agreement

router = APIRouter(prefix="/v1")
Deps = Annotated[Services, Depends(services)]
Manager = Annotated[Actor, Depends(guard("network:manage", 20))]
Customer = Annotated[Actor, Depends(guard("cards:own", 30))]
Version = Annotated[str, Field(pattern="^[A-Za-z0-9._-]{1,40}$")]


class ProposalInput(Input):
    receiver_id: UUID
    issuer_name: Name
    cents_per_point: int = Field(ge=1, le=100_000)
    exposure_limit_cents: int = Field(ge=100, le=MAX_CENTS)
    terms_version: Version


class AcceptInput(Input):
    version: int = Field(ge=1)
    name: Name


class SettleInput(Input):
    amount_cents: int = Field(gt=0, le=MAX_CENTS)


class NetworkTokenInput(Input):
    agreement_id: UUID
    account_id: UUID
    points: int = Field(ge=1, le=1_000_000)


class NetworkRedeemInput(Input):
    network_token: Token


class AgreementOutput(Output):
    id: UUID
    issuer_id: UUID
    receiver_id: UUID
    issuer_name: str
    receiver_name: str | None
    cents_per_point: int
    exposure_limit_cents: int
    terms_version: str
    version: int
    status: str


class AgreementListItem(AgreementOutput):
    outstanding_cents: int


class NetworkOption(BaseModel):
    agreement_id: UUID
    issuer_id: UUID
    receiver_name: str
    cents_per_point: int


class SettlementOutput(BaseModel):
    outstanding_cents: int


class NetworkRedemptionOutput(Output):
    id: UUID
    points: int
    value_cents: int
    issuer_name: str


@router.get("/network/agreements")
async def list_agreements(deps: Deps, actor: Manager) -> list[AgreementListItem]:
    async with deps.network(actor.tenant) as store:
        found = await store.agreements()
    return [
        AgreementListItem(
            **AgreementOutput.model_validate(item).model_dump(), outstanding_cents=amount
        )
        for item, amount in found
    ]


@router.post("/network/agreements", status_code=201)
async def propose(
    body: ProposalInput, key: IdempotencyKey, deps: Deps, actor: Manager
) -> AgreementOutput:
    async def operation(store: NetworkStore) -> Agreement:
        agreement = Agreement(
            uuid7(),
            actor.tenant,
            body.receiver_id,
            body.issuer_name,
            None,
            body.cents_per_point,
            body.exposure_limit_cents,
            body.terms_version,
            1,
            "PROPOSED",
        )
        return await network.propose(store, actor.tenant, actor.id, agreement)

    route = "POST /network/agreements"
    return await once(
        deps.network(actor.tenant), actor, route, key, body, AgreementOutput, operation
    )


@router.post("/network/agreements/{agreement_id}/accept")
async def accept(
    agreement_id: UUID, body: AcceptInput, deps: Deps, actor: Manager
) -> AgreementOutput:
    async with deps.network(actor.tenant) as store:
        return AgreementOutput.model_validate(
            await network.accept(
                store, actor.tenant, actor.id, agreement_id, body.version, body.name
            )
        )


@router.post("/network/agreements/{agreement_id}/suspend")
async def suspend(agreement_id: UUID, deps: Deps, actor: Manager) -> AgreementOutput:
    async with deps.network(actor.tenant) as store:
        return AgreementOutput.model_validate(await network.suspend(store, actor.id, agreement_id))


@router.post("/network/agreements/{agreement_id}/settlements", status_code=201)
async def settle(
    agreement_id: UUID, body: SettleInput, key: IdempotencyKey, deps: Deps, actor: Manager
) -> SettlementOutput:
    async def operation(store: NetworkStore) -> SettlementOutput:
        left = await network.settle(store, actor.tenant, actor.id, agreement_id, body.amount_cents)
        return SettlementOutput(outstanding_cents=left)

    route = f"POST /network/agreements/{agreement_id}/settlements"
    return await once(
        deps.network(actor.tenant), actor, route, key, body, SettlementOutput, operation
    )


@router.post("/network/redemptions", status_code=201)
async def redeem(
    body: NetworkRedeemInput,
    key: IdempotencyKey,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("redemptions:create", 30))],
) -> NetworkRedemptionOutput:
    async def operation(store: NetworkStore) -> object:
        return await network.redeem_across(
            store,
            actor.tenant,
            actor.branch_id,
            actor.id,
            actor.linked_customer_id,
            deps.qr.read_network(body.network_token),
        )

    route = "POST /network/redemptions"
    return await once(
        deps.network(actor.tenant), actor, route, key, body, NetworkRedemptionOutput, operation
    )


@router.get("/me/network")
async def options(deps: Deps, actor: Customer) -> list[NetworkOption]:
    return [
        NetworkOption(
            agreement_id=item.id,
            issuer_id=item.issuer_id,
            receiver_name=item.receiver_name or "",
            cents_per_point=item.cents_per_point,
        )
        for item in await deps.cards.network_options(actor.id)
    ]


@router.post("/me/network-tokens")
async def network_token(body: NetworkTokenInput, deps: Deps, actor: Customer) -> TokenOutput:
    cards = {card.account_id: card for card in await deps.cards.cards(actor.id)}
    found = {item.id: item for item in await deps.cards.network_options(actor.id)}
    card, agreement = cards.get(body.account_id), found.get(body.agreement_id)
    if card is None or agreement is None or agreement.issuer_id != card.tenant_id:
        raise AgreementNotFound
    if card.balance < body.points:
        raise InsufficientBalance
    token, expires_at = deps.qr.issue_network(
        actor.id, body.agreement_id, body.account_id, body.points
    )
    return TokenOutput(token=token, expires_at=expires_at)
