import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from service_kit.db import make_engine, scoped_transaction
from service_kit.telemetry import setup_telemetry
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from engagement.adapters.push import PushSender, WebPushSender
from engagement.adapters.repository import EngagementRepository
from engagement.application.ports import Promotion
from engagement.application.promotions import send_batch
from engagement.domain.policies import NEARBY_WINDOW, Segment

logger = logging.getLogger("engagement.send")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ENGAGEMENT_", extra="ignore")

    database_url: SecretStr
    worker_database_url: SecretStr
    vapid_private_key: SecretStr | None = None
    vapid_contact: str = ""
    otlp_endpoint: str | None = None


async def push_to(
    worker: AsyncEngine, sender: PushSender, customers: list[UUID], promotion: Promotion
) -> None:
    async with worker.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT id, endpoint, p256dh, auth FROM push_subscription"
                    " WHERE customer_id = ANY(:customers)"
                ),
                {"customers": customers},
            )
        ).all()
    slots = asyncio.Semaphore(10)
    near = promotion.segment == Segment.NEARBY
    ttl = int(NEARBY_WINDOW.total_seconds()) if near else 86_400

    async def deliver(row: object) -> UUID | None:
        item: dict[str, str] = row._mapping  # type: ignore[attr-defined]
        async with slots:
            alive = await sender.send(
                item["endpoint"],
                item["p256dh"],
                item["auth"],
                promotion.title,
                promotion.body,
                ttl,
            )
        return None if alive else UUID(str(item["id"]))

    gone = [item for item in await asyncio.gather(*(deliver(row) for row in rows)) if item]
    if gone:
        async with worker.begin() as connection:
            await connection.execute(
                text("DELETE FROM push_subscription WHERE id = ANY(:ids)"), {"ids": gone}
            )


async def send_due(
    worker: AsyncEngine, app: AsyncEngine, sender: PushSender | None, now: datetime
) -> int:
    async with worker.connect() as connection:
        due = (
            await connection.execute(
                text(
                    "SELECT id, tenant_id FROM promotion WHERE status IN ('SCHEDULED', 'SENDING')"
                    " AND scheduled_at <= :now ORDER BY scheduled_at LIMIT 100"
                ),
                {"now": now},
            )
        ).all()
    total = 0
    for row in due:
        while True:
            async with scoped_transaction(app, "app.tenant_id", row.tenant_id) as connection:
                repo = EngagementRepository(connection, row.tenant_id)
                batch = await send_batch(repo, row.id, now)
            if batch is None:
                break
            promotion, treated = batch
            total += len(treated)
            if sender and treated:
                await push_to(worker, sender, treated, promotion)
    return total


async def purge_nearby(worker: AsyncEngine) -> None:
    async with worker.begin() as connection:
        await connection.execute(
            text("DELETE FROM nearby WHERE seen_at < now() - CAST(:window AS interval)"),
            {"window": NEARBY_WINDOW},
        )


async def run() -> None:
    settings = Settings()
    setup_telemetry("engagement-send", settings.otlp_endpoint)
    worker = make_engine(settings.worker_database_url.get_secret_value(), 2)
    app = make_engine(settings.database_url.get_secret_value(), 2)
    sender = (
        WebPushSender(settings.vapid_private_key.get_secret_value(), settings.vapid_contact)
        if settings.vapid_private_key
        else None
    )
    await purge_nearby(worker)
    count = await send_due(worker, app, sender, datetime.now(UTC))
    logger.info("send_finished", extra={"count": count})
    await worker.dispose()
    await app.dispose()


if __name__ == "__main__":
    asyncio.run(run())
