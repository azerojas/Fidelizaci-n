from dataclasses import dataclass

from fastapi import Request
from service_kit.auth import MANAGERS, Role, TokenVerifier
from service_kit.clients import client_ip
from service_kit.guard import Guard
from service_kit.ratelimit import RateLimiter

from identity.application.ports.store import Scopes
from identity.application.ports.tools import Tools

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
    otp_daily_cap: int
    trust_client_ip_header: bool


def services(request: Request) -> Services:
    result: Services = request.app.state.services
    return result


async def limit(request: Request, name: str, value: str, hits: int, window: int) -> None:
    current = services(request)
    digest = current.tools.index.digest("rate-limit", value).hex()
    await current.limiter.check(f"{name}:{digest}", hits, window)


async def limit_ip(request: Request, name: str, hits: int, window: int = 60) -> str:
    ip = client_ip(request, services(request).trust_client_ip_header)
    await limit(request, f"ip:{name}", ip, hits, window)
    return ip
