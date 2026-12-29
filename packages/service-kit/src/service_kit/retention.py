import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence

from pydantic import SecretStr
from pydantic_settings import BaseSettings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from service_kit.db import make_engine
from service_kit.telemetry import setup_telemetry

BATCH = 2_000


def expired(table: str, key: str, condition: str) -> str:
    return (
        f"DELETE FROM {table} WHERE ({key}) IN"
        f" (SELECT {key} FROM {table} WHERE {condition} LIMIT :batch)"
    )


IDEMPOTENCY = expired(
    "idempotency_key", "tenant_id, actor_id, route, key", "created_at < now() - interval '1 day'"
)
OUTBOX = expired("outbox", "id", "published_at < now() - interval '7 days'")
RATE_LIMIT = expired(
    "rate_limit", "bucket", "window_start < extract(epoch FROM now() - interval '2 days')::bigint"
)
INBOX = expired("inbox", "consumer, event_id", "processed_at < now() - interval '30 days'")
PRODUCER = (IDEMPOTENCY, OUTBOX, RATE_LIMIT)
PLATFORM = (*PRODUCER, INBOX)


async def purge_in_batches(
    engine: AsyncEngine, statements: Sequence[str], batch: int = BATCH
) -> int:
    total = 0
    for statement in statements:
        while True:
            async with engine.begin() as connection:
                count = (await connection.execute(text(statement), {"batch": batch})).rowcount
            total += count
            if count < batch:
                break
    return total


class CleanupSettings(BaseSettings):
    worker_database_url: SecretStr
    otlp_endpoint: str | None = None


async def clean(
    service: str,
    url: SecretStr,
    otlp_endpoint: str | None,
    statements: Sequence[str],
    before: Callable[[AsyncEngine], Awaitable[None]] | None = None,
) -> None:
    setup_telemetry(f"{service}-cleanup", otlp_endpoint)
    engine = make_engine(url.get_secret_value(), 1)
    if before:
        await before(engine)
    count = await purge_in_batches(engine, statements)
    logging.getLogger(f"{service}.cleanup").info("cleanup_finished", extra={"count": count})
    await engine.dispose()


def main(service: str, settings: CleanupSettings) -> None:
    asyncio.run(clean(service, settings.worker_database_url, settings.otlp_endpoint, PLATFORM))
