import ipaddress
from dataclasses import dataclass

from fastapi import Request
from service_kit.auth import Role, TokenVerifier
from service_kit.guard import Guard
from service_kit.ratelimit import RateLimiter
from sqlalchemy.ext.asyncio import AsyncEngine

from identity.application.ports.store import Scopes
from identity.application.ports.tools import Tools

MANAGERS = frozenset({Role.OWNER, Role.ADMIN})
PERMISSIONS: dict[str, frozenset[Role]] = {
    "business:read": MANAGERS,
    "branches:write": MANAGERS,
    "staff:read": MANAGERS,
    "staff:write": MANAGERS,
    "devices:read": MANAGERS,
    "devices:write": MANAGERS,
    "profile:own": frozenset({Role.CUSTOMER}),
}
guard = Guard(PERMISSIONS)
QUARTER = 900
DAY = 86_400


@dataclass(frozen=True, slots=True)
class Services:
    scopes: Scopes
    tools: Tools
    access: TokenVerifier
    limiter: RateLimiter
    engine: AsyncEngine
    otp_daily_cap: int
    trust_client_ip_header: bool


def services(request: Request) -> Services:
    result: Services = request.app.state.services
    return result


def client_ip(request: Request) -> str:
    raw = request.client.host if request.client else ""
    if services(request).trust_client_ip_header:
        raw = request.headers.get("x-client-ip", raw)
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return "unknown"
    if isinstance(address, ipaddress.IPv6Address):
        return str(ipaddress.ip_network((address, 64), strict=False).network_address)
    return str(address)


async def limit(request: Request, name: str, value: str, hits: int, window: int) -> None:
    current = services(request)
    digest = current.tools.index.digest("rate-limit", value).hex()
    await current.limiter.check(f"{name}:{digest}", hits, window)


async def limit_ip(request: Request, name: str, hits: int, window: int = 60) -> str:
    ip = client_ip(request)
    await limit(request, f"ip:{name}", ip, hits, window)
    return ip
