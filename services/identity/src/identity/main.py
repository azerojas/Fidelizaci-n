from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from service_kit.auth import TokenVerifier, static_key
from service_kit.crypto import BlindIndex, FieldCipher, decode_key
from service_kit.db import make_engine
from service_kit.errors import install_http_defaults
from service_kit.ratelimit import RateLimiter
from service_kit.telemetry import setup_telemetry

from identity.adapters.external.access_tokens import SignedAccessTokens
from identity.adapters.external.hasher import Argon2Hasher
from identity.adapters.external.human_check import LocalCheck, TurnstileCheck
from identity.adapters.external.messaging import ConsoleSender
from identity.adapters.http.errors import install_domain_errors
from identity.adapters.http.private import router as private
from identity.adapters.http.public import health
from identity.adapters.http.public import router as public
from identity.adapters.http.security import Services
from identity.adapters.persistence.store import make_scopes
from identity.application.ports.tools import MessageSender, Tools
from identity.config import Settings, get_settings


def create_app(settings: Settings | None = None, sender: MessageSender | None = None) -> FastAPI:
    config = settings or get_settings()
    setup_telemetry("identity", config.otlp_endpoint)
    engines = [
        make_engine(url.get_secret_value(), config.pool_size)
        for url in (config.database_url, config.auth_database_url, config.customer_database_url)
    ]
    client = httpx.AsyncClient()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()
        for engine in engines:
            await engine.dispose()

    documented = config.environment != "production"
    app = FastAPI(
        title="identity",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if documented else None,
        redoc_url=None,
        openapi_url="/openapi.json" if documented else None,
    )
    tokens = SignedAccessTokens(
        config.access_token_private_key.get_secret_value(),
        config.access_token_issuer,
        config.access_token_audience,
    )
    human = (
        TurnstileCheck(client, config.turnstile_secret.get_secret_value())
        if config.turnstile_secret
        else LocalCheck()
    )
    keys = {version: decode_key(key) for version, key in config.versioned_keys().items()}
    app.state.services = Services(
        scopes=make_scopes(*engines),
        tools=Tools(
            FieldCipher(keys),
            BlindIndex(decode_key(config.index_key.get_secret_value())),
            Argon2Hasher(),
            tokens,
            sender or ConsoleSender(),
            human,
        ),
        access=TokenVerifier(
            static_key(tokens.public_pem),
            "EdDSA",
            config.access_token_issuer,
            config.access_token_audience,
        ),
        limiter=RateLimiter(engines[1]),
        engine=engines[1],
        otp_daily_cap=config.otp_daily_cap,
        trust_client_ip_header=config.trust_client_ip_header,
    )
    install_http_defaults(app, max_body_bytes=16_384)
    install_domain_errors(app)
    app.include_router(public)
    app.include_router(private)
    app.include_router(health)
    return app
