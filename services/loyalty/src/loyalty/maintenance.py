import asyncio
import logging
from datetime import UTC, datetime, timedelta

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from service_kit.db import make_engine
from service_kit.retention import PLATFORM, expired, purge_in_batches
from service_kit.telemetry import setup_telemetry
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from loyalty.adapters.persistence.unit_of_work import unit_of_work_factory
from loyalty.application.commands.expire import expire_account

logger = logging.getLogger("loyalty.maintenance")

DUE = text(
    "SELECT a.id, a.tenant_id, (p.rule->>'expires_after_days')::int AS days"
    " FROM loyalty_account a JOIN program p ON p.tenant_id = a.tenant_id AND p.id = a.program_id"
    " WHERE a.balance > 0 AND (p.rule->>'expires_after_days') IS NOT NULL AND a.id > :after"
    " ORDER BY a.id LIMIT 500"
)
PURGE = [
    expired("used_token", "jti", "expires_at < now() - interval '1 day'"),
    *PLATFORM,
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LOYALTY_", env_file=".env", extra="ignore")

    database_url: SecretStr
    worker_database_url: SecretStr
    otlp_endpoint: str | None = None


async def expire_all(worker: AsyncEngine, app: AsyncEngine, now: datetime) -> int:
    uow_for = unit_of_work_factory(app)
    after, count = "00000000-0000-0000-0000-000000000000", 0
    while True:
        async with worker.connect() as connection:
            rows = (await connection.execute(DUE, {"after": after})).all()
        if not rows:
            return count
        for row in rows:
            async with uow_for(row.tenant_id) as uow:
                count += await expire_account(uow, row.id, now - timedelta(days=row.days)) > 0
        after = rows[-1].id


async def run() -> None:
    settings = Settings()
    setup_telemetry("loyalty-maintenance", settings.otlp_endpoint)
    worker = make_engine(settings.worker_database_url.get_secret_value(), 1)
    app = make_engine(settings.database_url.get_secret_value(), 1)
    await purge_in_batches(worker, PURGE)
    count = await expire_all(worker, app, datetime.now(UTC))
    logger.info("maintenance_finished", extra={"count": count})
    await worker.dispose()
    await app.dispose()


if __name__ == "__main__":
    asyncio.run(run())
