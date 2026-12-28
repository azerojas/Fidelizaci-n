from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from service_kit.auth import TokenVerifier, jwks_key, static_key
from service_kit.db import make_engine
from service_kit.errors import install_http_defaults
from service_kit.ratelimit import RateLimiter
from service_kit.telemetry import setup_telemetry

from loyalty.adapters.external.qr_tokens import SignedQrTokens
from loyalty.adapters.http.errors import install_domain_errors
from loyalty.adapters.http.routes import health, internal, router
from loyalty.adapters.http.security import Services
from loyalty.adapters.persistence.card_reader import SqlCardReader
from loyalty.adapters.persistence.unit_of_work import unit_of_work_factory
from loyalty.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or get_settings()
    setup_telemetry("loyalty", config.otlp_endpoint)
    engine = make_engine(config.database_url.get_secret_value(), config.pool_size)
    customer_engine = make_engine(config.customer_database_url.get_secret_value(), config.pool_size)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()
        await customer_engine.dispose()

    public = config.environment != "production"
    app = FastAPI(
        title="loyalty",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if public else None,
        redoc_url=None,
        openapi_url="/openapi.json" if public else None,
    )
    internal_key = (
        static_key(config.internal_public_key)
        if config.internal_public_key
        else jwks_key(config.internal_jwks_url)
    )
    app.state.services = Services(
        uow=unit_of_work_factory(engine),
        cards=SqlCardReader(customer_engine),
        qr=SignedQrTokens(config.qr_private_key.get_secret_value()),
        access=TokenVerifier(
            static_key(config.access_token_public_key),
            "EdDSA",
            config.access_token_issuer,
            config.access_token_audience,
        ),
        internal=TokenVerifier(
            internal_key,
            config.internal_algorithm,
            config.internal_issuer,
            config.internal_audience,
        ),
        internal_account=config.internal_service_account,
        limiter=RateLimiter(engine),
        engine=engine,
    )
    install_http_defaults(app)
    install_domain_errors(app)
    app.include_router(router)
    app.include_router(internal)
    app.include_router(health)
    return app
