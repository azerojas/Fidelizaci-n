from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from identity.config import Settings
from identity.main import create_app
from identity_testing import Api, Business, Inbox
from platform_fixtures import admin_db, client
from platform_testing import Database, random_key, running_database
from pydantic import SecretStr

__all__ = ["admin_db", "client"]


@pytest.fixture(scope="session")
def database() -> Iterator[Database]:
    with running_database("identity") as result:
        yield result


@pytest.fixture(scope="session")
def inbox() -> Inbox:
    return Inbox()


@pytest.fixture(scope="session")
async def app(database: Database, inbox: Inbox) -> AsyncIterator[FastAPI]:
    signing = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    application = create_app(
        Settings(
            environment="local",
            database_url=SecretStr(database.url("app")),
            auth_database_url=SecretStr(database.url("auth")),
            customer_database_url=SecretStr(database.url("customer")),
            pool_size=20,
            access_token_private_key=SecretStr(signing.decode()),
            field_keys=SecretStr(f'{{"1": "{random_key()}"}}'),
            index_key=SecretStr(random_key()),
            messaging_provider="console",
            otp_daily_cap=10_000,
            trust_client_ip_header=True,
        ),
        inbox,
    )
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
def api(client: httpx.AsyncClient, inbox: Inbox) -> Api:
    return Api(client, inbox)


@pytest.fixture
async def shop(api: Api) -> Business:
    return await Business(api).setup()


@pytest.fixture
async def other_shop(client: httpx.AsyncClient, inbox: Inbox) -> Business:
    return await Business(Api(client, inbox)).setup()
