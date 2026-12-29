import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal

import httpx
from fastapi import FastAPI, Request, Response
from httpx_aiohttp import AiohttpTransport
from service_kit.auth import TokenVerifier, static_key
from service_kit.errors import (
    AppError,
    NotFound,
    Unauthorized,
    install_http_defaults,
)
from service_kit.telemetry import setup_telemetry

from gateway.config import Settings
from gateway.edge import (
    Edge,
    clear_session,
    cookie,
    enrolled,
    relay,
    required_cookie,
    session_view,
    with_device,
)
from gateway.routes_table import DEVICE_ROUTES, SESSION_ROUTES, find_service
from gateway.upstream import Upstream

Audience = Literal["c", "b"]
CONNECTIONS = httpx.Limits(max_connections=400, keepalive_expiry=30)


def create_app(
    settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    config = settings or Settings()
    setup_telemetry("gateway", config.otlp_endpoint)
    client = httpx.AsyncClient(
        transport=transport or AiohttpTransport(limits=CONNECTIONS), follow_redirects=False
    )
    upstream = Upstream(client, config.services(), config.use_iam)
    verifier = TokenVerifier(
        static_key(config.access_token_public_key),
        "EdDSA",
        config.access_token_issuer,
        config.access_token_audience,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(
        title="gateway", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    install_http_defaults(app)

    edge = Edge(config, verifier)

    @app.get("/{audience}/v1/session")
    async def session(audience: Audience, request: Request) -> dict[str, Any]:
        token = required_cookie(request, audience, "access", "Sin sesión")
        return session_view(verifier.verify(token))

    @app.post("/{audience}/v1/session/refresh")
    async def refresh(audience: Audience, request: Request) -> Response:
        edge.check_origin(request)
        token = required_cookie(request, audience, "refresh", "Sin sesión")
        headers, content = edge.refresh_call(request, token)
        result = await upstream.call("identity", "POST", "/auth/refresh", headers, content)
        if result.status_code == 200:
            return edge.open_session(audience, result.json())
        response = relay(result)
        if result.status_code == 401:
            clear_session(response, audience)
        return response

    @app.post("/{audience}/v1/session/logout")
    async def logout(audience: Audience, request: Request) -> Response:
        edge.check_origin(request)
        response = Response(status_code=204)
        if token := request.cookies.get(cookie(audience, "refresh")):
            headers, content = edge.refresh_call(request, token)
            result = await upstream.call("identity", "POST", "/auth/logout", headers, content)
            if result.status_code >= 500:
                raise AppError("No se pudo cerrar la sesión; vuelve a intentarlo")
        clear_session(response, audience)
        return response

    @app.get("/c/v1/home")
    async def home(request: Request) -> dict[str, Any]:
        headers = edge.headers(request, "c")
        if "Authorization" not in headers:
            raise Unauthorized("Sin sesión")

        async def part(service: str, path: str) -> Any:
            try:
                result = await upstream.call(service, "GET", path, headers)
            except AppError:
                return None
            if result.status_code == 401:
                raise Unauthorized("Sin sesión")
            return result.json() if result.status_code == 200 else None

        profile, cards, notices, bookings = await asyncio.gather(
            part("identity", "/me"),
            part("loyalty", "/me/cards"),
            part("engagement", "/me/notices"),
            part("booking", "/me/bookings"),
        )
        return {"profile": profile, "cards": cards, "notices": notices, "bookings": bookings}

    async def pass_through(request: Request, path: str) -> Response:
        headers, body = edge.device_headers(request), await request.body()
        return relay(await upstream.call("payments", "POST", path, headers, body))

    @app.post("/v1/webhooks/{kind}/{key}")
    async def webhook(kind: Literal["notipagos", "culqi"], key: str, request: Request) -> Response:
        if not key.replace("-", "").replace("_", "").isalnum() or len(key) > 100:
            raise NotFound("No encontrado")
        return await pass_through(request, f"/webhooks/{kind}/{key}")

    @app.post("/v1/devices/{action}")
    async def device(action: Literal["pair", "payments"], request: Request) -> Response:
        return await pass_through(request, f"/devices/{action}")

    @app.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.api_route("/{audience}/v1/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    async def proxy(audience: Audience, path: str, request: Request) -> Response:
        target = f"/{path}"
        service = find_service(audience, request.method, target)
        if service is None:
            raise NotFound("No encontrado")
        edge.check_origin(request)
        content = await request.body()
        if target in DEVICE_ROUTES:
            token = required_cookie(request, audience, "device", "Esta caja no está autorizada")
            content = with_device(content, token)
        headers = edge.headers(request, audience)
        result = await upstream.call(
            service, request.method, target, headers, content, request.url.query
        )
        if target in SESSION_ROUTES and result.status_code == 200:
            return edge.open_session(audience, result.json())
        if target == "/auth/devices" and result.status_code == 201:
            return enrolled(audience, result.json())
        response = relay(result)
        if target == "/me/erase" and result.status_code == 204:
            clear_session(response, audience)
        return response

    return app
