import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path

import asyncpg
import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from identity.config import Settings
from identity.main import create_app
from identity_testing import Api, Business, Inbox, random_key
from pydantic import SecretStr

SERVICE = Path(__file__).parents[1]


@dataclass(frozen=True)
class Database:
    host: str
    port: int

    def url(self, role: str) -> str:
        return (
            f"postgresql+asyncpg://identity_{role}:dev_{role}@{self.host}:{self.port}/db_identity"
        )

    async def connect(self, user: str, password: str, database: str) -> asyncpg.Connection:
        return await asyncpg.connect(
            host=self.host, port=self.port, user=user, password=password, database=database
        )

    async def role(self, role: str) -> asyncpg.Connection:
        return await self.connect(f"identity_{role}", f"dev_{role}", "db_identity")

    async def admin(self, database: str = "db_identity") -> asyncpg.Connection:
        return await self.connect("admin", "admin", database)


async def bootstrap(database: Database) -> None:
    connection = await database.admin("postgres")
    try:
        for statement in (SERVICE / "bootstrap.sql").read_text(encoding="utf-8").split(";"):
            if statement.strip():
                await connection.execute(statement)
    finally:
        await connection.close()


@pytest.fixture(scope="session")
def database() -> Iterator[Database]:
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:18-alpine", username="admin", password="admin") as server:
        result = Database(server.get_container_host_ip(), int(server.get_exposed_port(5432)))
        asyncio.run(bootstrap(result))
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=SERVICE,
            env=os.environ | {"IDENTITY_MIGRATION_DATABASE_URL": result.url("owner")},
            check=True,
        )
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


@pytest.fixture(scope="session")
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as result:
        yield result


@pytest.fixture(scope="session")
async def admin_db(database: Database) -> AsyncIterator[asyncpg.Connection]:
    connection = await database.admin()
    yield connection
    await connection.close()


@pytest.fixture
def api(client: httpx.AsyncClient, inbox: Inbox) -> Api:
    return Api(client, inbox)


@pytest.fixture
async def shop(api: Api) -> Business:
    return await Business(api).setup()


@pytest.fixture
async def other_shop(client: httpx.AsyncClient, inbox: Inbox) -> Business:
    return await Business(Api(client, inbox)).setup()
