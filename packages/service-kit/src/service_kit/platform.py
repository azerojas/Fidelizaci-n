import asyncio
import base64
import binascii
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Any, Protocol
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from pydantic import BaseModel, Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from service_kit.auth import Actor, TokenVerifier, bearer, jwks_key, static_key
from service_kit.context import set_correlation_id
from service_kit.db import make_engine, scoped_transaction
from service_kit.errors import Unauthorized, Unprocessable, install_http_defaults, problem
from service_kit.events import EventEnvelope
from service_kit.idempotency import body_hash, run_once
from service_kit.ratelimit import RateLimiter
from service_kit.repository import SqlRepository, TenantSession, tenant_scope
from service_kit.settings import Environment, PublicKey
from service_kit.telemetry import setup_telemetry

BRANCH_AUDIENCE = "fidelizacion-branch"
ErrorMap = dict[type[Exception], tuple[int, str, str]]
EventHandler = Callable[[EventEnvelope], Awaitable[str]]
EventAction = Callable[[Any, EventEnvelope], Awaitable[str]]
IdempotencyKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=8, max_length=128, pattern="^[A-Za-z0-9_-]+$")
]


class ServiceSettings(BaseSettings):
    environment: Environment = "production"
    database_url: SecretStr
    customer_database_url: SecretStr
    pool_size: int = Field(default=5, ge=1)
    access_token_issuer: str = "identity"
    access_token_audience: str = "fidelizacion"
    access_token_public_key: PublicKey
    internal_issuer: str = "https://accounts.google.com"
    internal_audience: str
    internal_service_account: str
    internal_jwks_url: str = "https://www.googleapis.com/oauth2/v3/certs"
    internal_public_key: PublicKey | None = None
    otlp_endpoint: str | None = None

    @model_validator(mode="after")
    def static_key_only_in_local(self) -> ServiceSettings:
        if self.environment != "local" and self.internal_public_key:
            raise ValueError("La clave interna estática solo se permite en local")
        return self


@dataclass(frozen=True, slots=True)
class BranchRef:
    tenant_id: UUID
    branch_id: UUID


@dataclass(frozen=True, slots=True)
class Core:
    engine: AsyncEngine
    customer_engine: AsyncEngine
    access: TokenVerifier
    branch: TokenVerifier
    internal: TokenVerifier
    internal_account: str
    limiter: RateLimiter

    @property
    def engines(self) -> tuple[AsyncEngine, ...]:
        return self.engine, self.customer_engine

    def tenant[S: TenantSession](
        self, kind: type[S], tenant_id: UUID
    ) -> AbstractAsyncContextManager[S]:
        return tenant_scope(kind, self.engine)(tenant_id)

    def customer(self, customer_id: UUID) -> AbstractAsyncContextManager[AsyncConnection]:
        return scoped_transaction(self.customer_engine, "app.customer_id", customer_id)

    def read_branch(self, token: str) -> BranchRef:
        claims = self.branch.verify(token)
        try:
            return BranchRef(UUID(claims["tenant_id"]), UUID(claims["sub"]))
        except (KeyError, ValueError) as exc:
            raise Unauthorized("Credencial inválida") from exc


def core_of(request: Request) -> Core:
    result: Core = request.app.state.services
    return result


CoreDep = Annotated[Core, Depends(core_of)]


def make_core(config: ServiceSettings) -> Core:
    engine = make_engine(config.database_url.get_secret_value(), config.pool_size)
    access_key = static_key(config.access_token_public_key)
    issuer = config.access_token_issuer
    internal_key = (
        static_key(config.internal_public_key)
        if config.internal_public_key
        else jwks_key(config.internal_jwks_url)
    )
    return Core(
        engine=engine,
        customer_engine=make_engine(
            config.customer_database_url.get_secret_value(), config.pool_size
        ),
        access=TokenVerifier(access_key, "EdDSA", issuer, config.access_token_audience),
        branch=TokenVerifier(access_key, "EdDSA", issuer, BRANCH_AUDIENCE),
        internal=TokenVerifier(
            internal_key,
            "EdDSA" if config.internal_public_key else "RS256",
            config.internal_issuer,
            config.internal_audience,
        ),
        internal_account=config.internal_service_account,
        limiter=RateLimiter(engine),
    )


class InternalServices(Protocol):
    @property
    def internal(self) -> TokenVerifier: ...

    @property
    def internal_account(self) -> str: ...


class AppSettings(Protocol):
    @property
    def environment(self) -> str: ...

    @property
    def otlp_endpoint(self) -> str | None: ...


async def internal_caller(request: Request) -> None:
    services: InternalServices = request.app.state.services
    claims = await asyncio.to_thread(
        services.internal.verify, bearer(request.headers.get("authorization"))
    )
    if claims.get("email") != services.internal_account or claims.get("email_verified") is not True:
        raise Unauthorized("Credencial inválida")


class PushMessage(BaseModel):
    data: str = Field(max_length=60_000)


class PushEnvelope(BaseModel):
    message: PushMessage


def event_router(handler_of: Callable[[Request], EventHandler]) -> APIRouter:
    router = APIRouter(prefix="/internal", dependencies=[Depends(internal_caller)])

    @router.post("/events")
    async def receive(body: PushEnvelope, request: Request) -> dict[str, str]:
        try:
            event = EventEnvelope.model_validate_json(
                base64.b64decode(body.message.data, validate=True)
            )
            set_correlation_id(event.correlation_id)
            return {"outcome": await handler_of(request)(event)}
        except (binascii.Error, ValidationError, ValueError) as exc:
            raise Unprocessable("Evento inválido") from exc

    return router


def consumer(
    kind: type[SqlRepository], actions: Mapping[str, EventAction]
) -> Callable[[Request], EventHandler]:
    def handler_of(request: Request) -> EventHandler:
        core = core_of(request)

        async def handle(event: EventEnvelope) -> str:
            action = actions.get(event.type)
            if action is None:
                return "IGNORED"
            async with core.tenant(kind, event.tenant_id) as repo:
                if not await repo.claim_event(event.event_id):
                    return "DUPLICATE"
                return await action(repo, event)

        return handle

    return handler_of


def make_app(
    name: str,
    config: AppSettings,
    services: object,
    engines: Sequence[AsyncEngine],
    routers: Sequence[APIRouter],
    errors: ErrorMap,
    on_close: Callable[[], Awaitable[None]] | None = None,
    max_body_bytes: int = 65_536,
) -> FastAPI:
    setup_telemetry(name, config.otlp_endpoint)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if on_close:
            await on_close()
        for engine in engines:
            await engine.dispose()

    documented = config.environment != "production"
    app = FastAPI(
        title=name,
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if documented else None,
        redoc_url=None,
        openapi_url="/openapi.json" if documented else None,
    )
    app.state.services = services
    install_http_defaults(app, max_body_bytes)

    async def on_known_error(_: Request, exc: Exception) -> Response:
        return problem(*errors[type(exc)])

    for error in errors:
        app.add_exception_handler(error, on_known_error)
    for router in routers:
        app.include_router(router)

    @app.get("/health/live", include_in_schema=False)
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", include_in_schema=False)
    async def ready() -> dict[str, str]:
        async with engines[0].connect() as connection:
            await connection.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


async def once[S: TenantSession, T: BaseModel](
    core: Core,
    kind: type[S],
    tenant_id: UUID,
    actor: Actor,
    route: str,
    key: str,
    body: BaseModel,
    output: type[T],
    operation: Callable[[S], Awaitable[object]],
) -> T:
    digest = body_hash(body.model_dump(mode="json", exclude={"branch_token"}))
    scope = core.tenant(kind, tenant_id)
    return await run_once(scope, tenant_id, actor.id, route, key, digest, output, operation)
