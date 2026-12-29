import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid7

import httpx
from fastapi import APIRouter, Depends, Path, Request
from pydantic import BaseModel, Field, StringConstraints
from service_kit.auth import MANAGERS, STAFF, Actor, Role
from service_kit.clients import client_ip
from service_kit.crypto import BlindIndex, FieldCipher
from service_kit.errors import Unprocessable
from service_kit.events import EventEnvelope
from service_kit.guard import Guard
from service_kit.platform import Core, CoreDep, IdempotencyKey, consumer, event_router, once
from service_kit.schemas import MAX_CENTS, Input, Output, Token
from sqlalchemy import text

from payments.adapters.repository import INTENT, SOURCE, PaymentRepository
from payments.adapters.sources import parse_device_key, secret_name, valid_culqi_secret
from payments.application import payments as use_cases
from payments.application.errors import InvalidSource, NotFound, SourceNotConfigured
from payments.application.ports import PaymentSource, SecretStore
from payments.domain.models import Intent, Payment, Source

guard = Guard(
    {
        "sources:manage": MANAGERS,
        "payments:read": STAFF,
        "payments:confirm": frozenset({Role.CASHIER}),
        "payments:refund": MANAGERS,
        "payers:read": MANAGERS,
        "intents:own": frozenset({Role.CUSTOMER}),
    }
)
router = APIRouter(prefix="/v1")
Cents = Annotated[int, Field(gt=0, le=MAX_CENTS)]


@dataclass(frozen=True, slots=True)
class Tools:
    cipher: FieldCipher
    index: BlindIndex
    secrets: SecretStore
    sources: dict[str, PaymentSource]
    client: httpx.AsyncClient
    trust_client_ip_header: bool = False


def tools_of(request: Request) -> Tools:
    result: Tools = request.app.state.tools
    return result


ToolsDep = Annotated[Tools, Depends(tools_of)]


class SourceInput(Input):
    kind: Literal["notipagos", "culqi", "android"]
    branch_id: UUID
    is_primary: bool = True
    secret: Annotated[str, StringConstraints(min_length=16, max_length=4096)] | None = None


class SourceOutput(Output):
    id: UUID
    branch_id: UUID
    kind: str
    is_primary: bool
    last_seen_at: datetime | None


class CreatedSource(SourceOutput):
    key: str


class SettingsInput(Input):
    stamp_without_scan: bool


class IntentInput(Input):
    branch_token: Token
    amount_cents: Cents


class NewIntentInput(IntentInput):
    cash: bool = False


class IntentOutput(Output):
    id: UUID
    amount_cents: int
    status: str
    expires_at: datetime
    booking_id: UUID | None
    cash: bool


class RequestOutput(Output):
    id: UUID
    customer_id: UUID
    amount_cents: int
    expires_at: datetime
    cash: bool


class ClaimOutput(BaseModel):
    found: bool


class ConfirmInput(Input):
    customer_id: UUID


class PaymentOutput(BaseModel):
    id: UUID
    branch_id: UUID
    wallet: str
    amount_cents: int
    status: str
    occurred_at: datetime
    payer_name: str | None = None
    candidates: list[UUID] = []


class PayerOutput(BaseModel):
    customer_id: UUID
    name: str


class PairInput(Input):
    code: Annotated[str, StringConstraints(min_length=20, max_length=100)]
    public_key: Annotated[str, StringConstraints(max_length=1000)]


class PairOutput(BaseModel):
    device_id: UUID


class Received(BaseModel):
    results: list[str]


def short_name(name: str) -> str:
    parts = name.split()
    return " ".join([parts[0], *(f"{part[0]}." for part in parts[1:3])]) if parts else ""


def show(payment: Payment, tools: Tools, candidates: list[UUID] | None = None) -> PaymentOutput:
    name = (
        tools.cipher.open("payment_event", "payer_name_enc", payment.id, payment.payer_name_enc)
        if payment.payer_name_enc
        else None
    )
    return PaymentOutput(
        id=payment.id,
        branch_id=payment.branch_id,
        wallet=payment.wallet,
        amount_cents=payment.amount_cents,
        status=payment.status,
        occurred_at=payment.occurred_at,
        payer_name=short_name(name) if name else None,
        candidates=candidates or [],
    )


@router.get("/payment-sources")
async def list_sources(
    core: CoreDep, actor: Annotated[Actor, Depends(guard("sources:manage", 60))]
) -> list[SourceOutput]:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        found = await repo.sources()
    return [SourceOutput.model_validate(item) for item in found]


@router.post("/payment-sources", status_code=201)
async def create_source(
    body: SourceInput,
    core: CoreDep,
    tools: ToolsDep,
    actor: Annotated[Actor, Depends(guard("sources:manage", 10))],
) -> CreatedSource:
    if body.kind not in tools.sources:
        raise SourceNotConfigured
    if (body.kind == "android") != (body.secret is None):
        raise Unprocessable("Esta fuente necesita su clave")
    if body.kind == "culqi" and not valid_culqi_secret(body.secret or ""):
        raise Unprocessable("La clave de Culqi necesita user, password y api_key")
    source = Source(uuid7(), actor.tenant, body.branch_id, body.kind, body.is_primary)
    key = secrets.token_urlsafe(32)
    if body.secret:
        await tools.secrets.put(secret_name(source.id), body.secret)
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        await repo.add_source(source, tools.index.digest("source-key", key))
        await repo.audit(actor.id, "source.create", source.id)
    return CreatedSource(**SourceOutput.model_validate(source).model_dump(), key=key)


@router.delete("/payment-sources/{source_id}", status_code=204)
async def delete_source(
    source_id: UUID, core: CoreDep, actor: Annotated[Actor, Depends(guard("sources:manage", 20))]
) -> None:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        if not await repo.revoke_source(source_id):
            raise NotFound
        await repo.audit(actor.id, "source.revoke", source_id)


@router.get("/payment-settings")
async def get_settings(
    core: CoreDep, actor: Annotated[Actor, Depends(guard("sources:manage", 60))]
) -> SettingsInput:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        enabled = await repo.stamp_without_scan()
    return SettingsInput(stamp_without_scan=enabled)


@router.put("/payment-settings", status_code=204)
async def put_settings(
    body: SettingsInput,
    core: CoreDep,
    actor: Annotated[Actor, Depends(guard("sources:manage", 20))],
) -> None:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        await repo.set_stamp_without_scan(body.stamp_without_scan)
        await repo.audit(actor.id, "settings.update", actor.tenant)


@router.post("/me/payment-intents", status_code=201)
async def post_intent(
    body: NewIntentInput,
    key: IdempotencyKey,
    core: CoreDep,
    actor: Annotated[Actor, Depends(guard("intents:own", 10))],
) -> IntentOutput:
    branch = core.read_branch(body.branch_token)

    async def operation(repo: PaymentRepository) -> Intent:
        return await use_cases.create_intent(
            repo, branch.branch_id, actor.id, body.amount_cents, cash=body.cash
        )

    route = "POST /me/payment-intents"
    return await once(
        core, PaymentRepository, branch.tenant_id, actor, route, key, body, IntentOutput, operation
    )


@router.get("/me/payment-intents/{intent_id}")
async def get_intent(
    intent_id: UUID, core: CoreDep, actor: Annotated[Actor, Depends(guard("intents:own", 120))]
) -> IntentOutput:
    async with core.customer(actor.id) as connection:
        row = (
            await connection.execute(
                text(f"{INTENT} WHERE id = :id AND customer_id = :customer"),
                {"id": intent_id, "customer": actor.id},
            )
        ).first()
    if row is None:
        raise NotFound
    return IntentOutput.model_validate(row)


@router.post("/me/payment-claims")
async def post_claim(
    body: IntentInput,
    core: CoreDep,
    actor: Annotated[Actor, Depends(guard("intents:own", 10))],
) -> ClaimOutput:
    branch = core.read_branch(body.branch_token)
    async with core.tenant(PaymentRepository, branch.tenant_id) as repo:
        found = await use_cases.claim_payment(repo, branch.branch_id, actor.id, body.amount_cents)
    return ClaimOutput(found=found > 0)


@router.get("/payments")
async def list_payments(
    core: CoreDep,
    tools: ToolsDep,
    actor: Annotated[Actor, Depends(guard("payments:read", 60))],
    status: Literal["REVIEW", "UNMATCHED", "MATCHED", "REFUNDED"] = "REVIEW",
) -> list[PaymentOutput]:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        found = await repo.payments(status, actor.branch_id)
        undecided = status in ("REVIEW", "UNMATCHED") and found
        people = await repo.people([item.id for item in found]) if undecided else {}
    return [show(item, tools, people.get(item.id, [])) for item in found]


@router.get("/payers")
async def list_payers(
    core: CoreDep, tools: ToolsDep, actor: Annotated[Actor, Depends(guard("payers:read", 30))]
) -> list[PayerOutput]:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        found = await repo.payers()
    names = {
        item.customer_id: short_name(
            tools.cipher.open("payment_event", "payer_name_enc", item.id, item.payer_name_enc)
        )
        for item in found
    }
    return [PayerOutput(customer_id=key, name=name) for key, name in names.items() if name]


@router.post("/payments/{payment_id}/confirm")
async def confirm_payment(
    payment_id: UUID,
    body: ConfirmInput,
    core: CoreDep,
    tools: ToolsDep,
    actor: Annotated[Actor, Depends(guard("payments:confirm", 30))],
) -> PaymentOutput:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        return show(
            await use_cases.confirm(
                repo,
                actor.id,
                actor.linked_customer_id,
                actor.branch_id,
                payment_id,
                body.customer_id,
            ),
            tools,
        )


@router.get("/payment-requests")
async def list_requests(
    core: CoreDep, actor: Annotated[Actor, Depends(guard("payments:confirm", 60))]
) -> list[RequestOutput]:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        found = await repo.requests(actor.branch_id)
    return [RequestOutput.model_validate(item) for item in found]


@router.post("/payment-requests/{intent_id}/approve")
async def approve_payment_request(
    intent_id: UUID,
    core: CoreDep,
    tools: ToolsDep,
    actor: Annotated[Actor, Depends(guard("payments:confirm", 30))],
) -> PaymentOutput:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        return show(
            await use_cases.approve_request(
                repo, actor.id, actor.linked_customer_id, actor.branch_id, intent_id
            ),
            tools,
        )


@router.post("/payment-requests/{intent_id}/reject", status_code=204)
async def reject_payment_request(
    intent_id: UUID,
    core: CoreDep,
    actor: Annotated[Actor, Depends(guard("payments:confirm", 30))],
) -> None:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        await use_cases.reject_request(repo, actor.id, actor.branch_id, intent_id)


@router.post("/payments/{payment_id}/refund")
async def refund_payment(
    payment_id: UUID,
    core: CoreDep,
    tools: ToolsDep,
    actor: Annotated[Actor, Depends(guard("payments:refund", 20))],
) -> PaymentOutput:
    async with core.tenant(PaymentRepository, actor.tenant) as repo:
        return show(await use_cases.refund(repo, actor.id, payment_id), tools)


async def find_source(core: Core, condition: str, **params: Any) -> Source:
    async with core.engine.begin() as connection:
        for name, value in params.items():
            await connection.execute(
                text("SELECT set_config(:name, :value, true)"),
                {"name": f"app.source_{name}", "value": str(value)},
            )
        row = (
            await connection.execute(text(f"{SOURCE} WHERE active AND {condition}"), params)
        ).first()
    if row is None:
        raise InvalidSource
    return Source(**row._mapping)


async def ingest(core: Core, tools: Tools, source: Source, request: Request) -> Received:
    raw = await request.body()
    headers = {name.lower(): value for name, value in request.headers.items()}
    try:
        items = await tools.sources[source.kind].read(source, headers, raw)
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError) as exc:
        raise Unprocessable("Notificación inválida") from exc
    async with core.tenant(PaymentRepository, source.tenant_id) as repo:
        if source.kind == "android" and not await repo.use_nonce(source.id, headers["x-nonce"]):
            raise InvalidSource
        await repo.mark_seen(source.id)
        return Received(
            results=[
                await use_cases.receive(repo, tools.cipher, tools.index, source, item)
                for item in items
            ]
        )


@router.post("/webhooks/{kind}/{key}")
async def webhook(
    kind: Literal["notipagos", "culqi"],
    key: Annotated[str, Path(min_length=20, max_length=100)],
    request: Request,
    core: CoreDep,
    tools: ToolsDep,
) -> Received:
    if kind not in tools.sources:
        raise InvalidSource
    digest = tools.index.digest("source-key", key)
    await core.limiter.check(f"webhook:{digest.hex()}", 600, 60)
    source = await find_source(
        core, "key_hmac = decode(:key, 'hex') AND kind = :kind", key=digest.hex(), kind=kind
    )
    return await ingest(core, tools, source, request)


@router.post("/devices/pair")
async def pair_device(
    body: PairInput, request: Request, core: CoreDep, tools: ToolsDep
) -> PairOutput:
    digest = tools.index.digest("source-key", body.code).hex()
    host = client_ip(request, tools.trust_client_ip_header)
    address = tools.index.digest("rate-limit", host).hex()
    await core.limiter.check(f"pair:{address}", 20, 900)
    parse_device_key(body.public_key)
    source = await find_source(
        core, "key_hmac = decode(:key, 'hex') AND kind = :kind", key=digest, kind="android"
    )
    async with core.tenant(PaymentRepository, source.tenant_id) as repo:
        await repo.pair_device(source.id, body.public_key)
        await repo.audit(source.id, "device.pair", source.id)
    return PairOutput(device_id=source.id)


@router.post("/devices/payments")
async def device_payments(request: Request, core: CoreDep, tools: ToolsDep) -> Received:
    try:
        device_id = UUID(request.headers.get("x-device-id", ""))
    except ValueError as exc:
        raise InvalidSource from exc
    await core.limiter.check(f"device:{device_id}", 120, 60)
    source = await find_source(core, "id = :id AND kind = 'android'", id=device_id)
    return await ingest(core, tools, source, request)


class DepositData(BaseModel):
    booking_id: UUID
    customer_id: UUID
    branch_id: UUID
    amount_cents: int = Field(gt=0)
    expires_at: datetime


async def on_deposit(repo: PaymentRepository, event: EventEnvelope) -> str:
    data = DepositData.model_validate(event.data)
    await use_cases.create_intent(
        repo,
        data.branch_id,
        data.customer_id,
        data.amount_cents,
        data.booking_id,
        data.expires_at,
    )
    return "INTENT_CREATED"


internal = event_router(consumer(PaymentRepository, {"booking.deposit_requested": on_deposit}))
