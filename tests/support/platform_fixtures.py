from collections.abc import AsyncIterator

import asyncpg
import httpx
import pytest
from fastapi import FastAPI
from platform_testing import Database, Tenant


@pytest.fixture(scope="session")
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as result:
        yield result


@pytest.fixture(scope="session")
async def admin_db(database: Database) -> AsyncIterator[asyncpg.Connection]:
    connection = await database.connect()
    yield connection
    await connection.close()


@pytest.fixture
def shop(client: httpx.AsyncClient) -> Tenant:
    return Tenant(client)


@pytest.fixture
def other(client: httpx.AsyncClient) -> Tenant:
    return Tenant(client)
