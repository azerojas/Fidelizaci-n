import asyncio
import logging

from opentelemetry import metrics
from pydantic_settings import SettingsConfigDict
from service_kit.retention import PLATFORM, CleanupSettings, clean, expired
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

logger = logging.getLogger("payments.cleanup")

STATEMENTS = [
    "UPDATE payment_event SET payer_name_enc = NULL, payer_name_hmac = NULL"
    " WHERE id IN (SELECT id FROM payment_event WHERE payer_name_enc IS NOT NULL"
    " AND received_at < now() - interval '30 days' LIMIT :batch)",
    "UPDATE payment_intent SET status = 'EXPIRED'"
    " WHERE id IN (SELECT id FROM payment_intent WHERE status = 'OPEN'"
    " AND expires_at < now() - interval '1 day' LIMIT :batch) AND status = 'OPEN'",
    expired("device_nonce", "source_id, nonce", "created_at < now() - interval '1 day'"),
    *PLATFORM,
]


class Settings(CleanupSettings):
    model_config = SettingsConfigDict(env_prefix="PAYMENTS_", extra="ignore")


async def check_devices(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        result = await connection.execute(
            text(
                "SELECT count(*) FROM payment_source WHERE kind = 'android' AND active"
                " AND last_seen_at < now() - interval '3 hours'"
            )
        )
        silent = int(result.scalar_one())
    metrics.get_meter("payments").create_gauge("payments.devices.silent").set(silent)
    logger.info("devices_checked", extra={"count": silent})


async def run() -> None:
    settings = Settings()
    url, endpoint = settings.worker_database_url, settings.otlp_endpoint
    await clean("payments", url, endpoint, STATEMENTS, check_devices)


if __name__ == "__main__":
    asyncio.run(run())
