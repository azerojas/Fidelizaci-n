from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Any

from fastapi import Request
from pydantic import BaseModel
from service_kit.auth import MANAGERS, STAFF, Actor, Role, TokenVerifier
from service_kit.guard import Guard
from service_kit.idempotency import Ledger, body_hash, run_once
from service_kit.platform import BranchRef
from service_kit.ratelimit import RateLimiter

from loyalty.application.ports.cards import CardReader
from loyalty.application.ports.network import NetworkFactory
from loyalty.application.ports.qr import QrTokens
from loyalty.application.ports.unit_of_work import UnitOfWorkFactory

PERMISSIONS: dict[str, frozenset[Role]] = {
    "programs:read": STAFF,
    "programs:write": MANAGERS,
    "logo:write": MANAGERS,
    "debts:read": MANAGERS,
    "stamps:grant": frozenset({Role.CASHIER}),
    "redemptions:create": frozenset({Role.CASHIER}),
    "network:manage": MANAGERS,
    "cards:own": frozenset({Role.CUSTOMER}),
}


@dataclass(frozen=True, slots=True)
class Services:
    uow: UnitOfWorkFactory
    cards: CardReader
    network: NetworkFactory
    qr: QrTokens
    access: TokenVerifier
    internal: TokenVerifier
    internal_account: str
    limiter: RateLimiter
    read_branch: Callable[[str], BranchRef]


def services(request: Request) -> Services:
    result: Services = request.app.state.services
    return result


guard = Guard(PERMISSIONS)


async def once[S: Ledger, T: BaseModel](
    scope: AbstractAsyncContextManager[S],
    actor: Actor,
    route: str,
    key: str,
    body: BaseModel,
    output: type[T],
    operation: Callable[[S], Awaitable[object]],
    extra: dict[str, Any] | None = None,
) -> T:
    digest = body_hash(body.model_dump(mode="json") | (extra or {}))
    return await run_once(scope, actor.tenant, actor.id, route, key, digest, output, operation)
