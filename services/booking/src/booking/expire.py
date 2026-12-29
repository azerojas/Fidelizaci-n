import asyncio
import logging

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from service_kit.db import make_engine, scoped_transaction
from service_kit.telemetry import setup_telemetry
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from booking.adapters.repository import BookingRepository
from booking.application.bookings import expire_overdue

logger = logging.getLogger("booking.expire")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BOOKING_", extra="ignore")

    database_url: SecretStr
    worker_database_url: SecretStr
    otlp_endpoint: str | None = None


async def expire_all(worker: AsyncEngine, app: AsyncEngine) -> int:
    async with worker.begin() as connection:
        rows = await connection.execute(
            text(
                "SELECT DISTINCT tenant_id FROM booking"
                " WHERE status = 'PENDING_PAYMENT' AND hold_expires_at <= now()"
            )
        )
        tenants = [row.tenant_id for row in rows]
    count = 0
    for tenant_id in tenants:
        async with scoped_transaction(app, "app.tenant_id", tenant_id) as connection:
            count += await expire_overdue(BookingRepository(connection, tenant_id))
    return count


async def run() -> None:
    settings = Settings()
    setup_telemetry("booking-expire", settings.otlp_endpoint)
    worker = make_engine(settings.worker_database_url.get_secret_value(), 1)
    app = make_engine(settings.database_url.get_secret_value(), 1)
    logger.info("expire_finished", extra={"count": await expire_all(worker, app)})
    await worker.dispose()
    await app.dispose()


if __name__ == "__main__":
    asyncio.run(run())
