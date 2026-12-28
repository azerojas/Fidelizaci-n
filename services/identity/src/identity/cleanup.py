import asyncio
import logging

from service_kit.db import make_engine
from service_kit.telemetry import setup_telemetry
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from identity.config import CleanupSettings

logger = logging.getLogger("identity.cleanup")

STATEMENTS = [
    "DELETE FROM challenge WHERE expires_at < now() - interval '1 day'",
    "DELETE FROM refresh_family WHERE expires_at < now() - interval '7 days'",
    "DELETE FROM idempotency_key WHERE created_at < now() - interval '1 day'",
]


async def purge(engine: AsyncEngine) -> int:
    async with engine.begin() as connection:
        return sum([(await connection.execute(text(item))).rowcount for item in STATEMENTS])


async def run() -> None:
    settings = CleanupSettings()
    setup_telemetry("identity-cleanup", settings.otlp_endpoint)
    engine = make_engine(settings.auth_database_url.get_secret_value(), 1)
    logger.info("cleanup_finished", extra={"count": await purge(engine)})
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run())
