import asyncio
import logging
import sys
from uuid import UUID

from opentelemetry import metrics
from service_kit.db import make_engine
from service_kit.telemetry import setup_telemetry
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from loyalty.config import AuditorSettings

logger = logging.getLogger("loyalty.reconcile")

MISMATCHES = text(
    "SELECT a.id, a.tenant_id FROM loyalty_account a LEFT JOIN loyalty_ledger l"
    " ON l.tenant_id = a.tenant_id AND l.account_id = a.id"
    " GROUP BY a.id, a.tenant_id, a.balance HAVING a.balance <> coalesce(sum(l.delta), 0)"
)


async def find_mismatches(engine: AsyncEngine) -> list[tuple[UUID, UUID]]:
    async with engine.connect() as connection:
        return [(row.id, row.tenant_id) for row in await connection.execute(MISMATCHES)]


async def run() -> int:
    settings = AuditorSettings()
    setup_telemetry("loyalty-reconcile", settings.otlp_endpoint)
    engine = make_engine(settings.auditor_database_url.get_secret_value(), 1)
    mismatches = await find_mismatches(engine)
    await engine.dispose()
    metrics.get_meter("loyalty").create_gauge("loyalty.balance.mismatches").set(len(mismatches))
    for account_id, tenant_id in mismatches:
        logger.error("balance_mismatch", extra={"account_id": account_id, "tenant_id": tenant_id})
    logger.info("reconcile_finished", extra={"count": len(mismatches)})
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
