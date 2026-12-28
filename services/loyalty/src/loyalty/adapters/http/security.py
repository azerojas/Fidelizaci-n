import asyncio
from dataclasses import dataclass

from fastapi import Request
from service_kit.auth import Role, TokenVerifier, bearer
from service_kit.errors import Unauthorized
from service_kit.guard import Guard
from service_kit.ratelimit import RateLimiter
from sqlalchemy.ext.asyncio import AsyncEngine

from loyalty.application.ports.cards import CardReader
from loyalty.application.ports.qr import QrTokens
from loyalty.application.ports.unit_of_work import UnitOfWorkFactory

PERMISSIONS: dict[str, frozenset[Role]] = {
    "programs:read": frozenset({Role.OWNER, Role.ADMIN, Role.CASHIER}),
    "programs:write": frozenset({Role.OWNER, Role.ADMIN}),
    "debts:read": frozenset({Role.OWNER, Role.ADMIN}),
    "stamps:grant": frozenset({Role.CASHIER}),
    "redemptions:create": frozenset({Role.CASHIER}),
    "cards:own": frozenset({Role.CUSTOMER}),
}


@dataclass(frozen=True, slots=True)
class Services:
    uow: UnitOfWorkFactory
    cards: CardReader
    qr: QrTokens
    access: TokenVerifier
    internal: TokenVerifier
    internal_account: str
    limiter: RateLimiter
    engine: AsyncEngine


def services(request: Request) -> Services:
    result: Services = request.app.state.services
    return result


guard = Guard(PERMISSIONS)


async def internal_caller(request: Request) -> None:
    current = services(request)
    claims = await asyncio.to_thread(
        current.internal.verify, bearer(request.headers.get("authorization"))
    )
    if claims.get("email") != current.internal_account or claims.get("email_verified") is not True:
        raise Unauthorized("Credencial inválida")
