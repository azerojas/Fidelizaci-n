from collections.abc import Awaitable, Callable, Mapping
from typing import Protocol

from fastapi import Request

from service_kit.auth import Actor, Role, TokenVerifier, actor_from_claims, bearer
from service_kit.errors import Forbidden
from service_kit.ratelimit import RateLimiter


class GuardServices(Protocol):
    @property
    def access(self) -> TokenVerifier: ...

    @property
    def limiter(self) -> RateLimiter: ...


class Guard:
    def __init__(self, permissions: Mapping[str, frozenset[Role]]) -> None:
        self._permissions = permissions

    def __call__(
        self, permission: str, limit: int, window_seconds: int = 60
    ) -> Callable[[Request], Awaitable[Actor]]:
        allowed = self._permissions[permission]

        async def check(request: Request) -> Actor:
            services: GuardServices = request.app.state.services
            actor = actor_from_claims(
                services.access.verify(bearer(request.headers.get("authorization")))
            )
            if actor.role not in allowed:
                raise Forbidden("Sin permiso")
            bucket = f"{request.method} {request.scope['route'].path}:{actor.id}"
            await services.limiter.check(bucket, limit, window_seconds)
            return actor

        return check
