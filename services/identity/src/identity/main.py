import httpx
from fastapi import FastAPI
from service_kit.auth import TokenVerifier, static_key
from service_kit.crypto import BlindIndex, decode_key, load_cipher
from service_kit.db import make_engine
from service_kit.platform import make_app
from service_kit.ratelimit import RateLimiter

from identity.adapters.external.access_tokens import SignedAccessTokens
from identity.adapters.external.hasher import Argon2Hasher
from identity.adapters.external.human_check import LocalCheck, TurnstileCheck
from identity.adapters.external.messaging import ConsoleSender
from identity.adapters.http.errors import ERRORS
from identity.adapters.http.private import router as private
from identity.adapters.http.public import router as public
from identity.adapters.http.security import Services
from identity.adapters.persistence.store import make_scopes
from identity.application.ports.tools import MessageSender, Tools
from identity.config import Settings, get_settings


def create_app(settings: Settings | None = None, sender: MessageSender | None = None) -> FastAPI:
    config = settings or get_settings()
    auth, app, customer = (
        make_engine(url.get_secret_value(), config.pool_size)
        for url in (config.auth_database_url, config.database_url, config.customer_database_url)
    )
    client = httpx.AsyncClient()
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
    services = Services(
        scopes=make_scopes(app, auth, customer),
        tools=Tools(
            load_cipher(config.field_keys.get_secret_value()),
            BlindIndex(decode_key(config.index_key.get_secret_value())),
            Argon2Hasher(),
            tokens,
            sender or ConsoleSender(),
            human,
            config.skip_codes,
        ),
        access=TokenVerifier(
            static_key(tokens.public_pem),
            "EdDSA",
            config.access_token_issuer,
            config.access_token_audience,
        ),
        limiter=RateLimiter(auth),
        otp_daily_cap=config.otp_daily_cap,
        trust_client_ip_header=config.trust_client_ip_header,
    )
    return make_app(
        "identity",
        config,
        services,
        (auth, app, customer),
        [public, private],
        ERRORS,
        client.aclose,
        max_body_bytes=16_384,
    )
