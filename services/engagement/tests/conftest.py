from collections.abc import AsyncIterator, Iterator

import pytest
from engagement_testing import build_app
from fastapi import FastAPI
from platform_fixtures import admin_db, client, other, shop
from platform_testing import Database, running_database

__all__ = ["admin_db", "client", "other", "shop"]


@pytest.fixture(scope="session")
def database() -> Iterator[Database]:
    with running_database("engagement") as result:
        yield result


@pytest.fixture(scope="session")
async def app(database: Database) -> AsyncIterator[FastAPI]:
    application = build_app(database)
    async with application.router.lifespan_context(application):
        yield application
