from datetime import UTC, datetime
from uuid import UUID, uuid7

from engagement.main import Settings, create_app
from fastapi import FastAPI
from platform_testing import Database, Tenant

NOON = datetime.now(UTC).replace(hour=17, minute=0)


def build_app(database: Database) -> FastAPI:
    return create_app(Settings(**database.settings()))


async def consent(
    shop: Tenant,
    customer: UUID,
    granted: bool = True,
    version: int = 1,
    purpose: str = "MARKETING",
) -> str:
    data = {"customer_id": str(customer), "purpose": purpose, "granted": granted}
    return await shop.push(shop.event("consent.changed", data | {"policy_version": "1"}, version))


async def pay(
    shop: Tenant, customer: UUID, payment: UUID | None = None, moment: datetime | None = None
) -> str:
    data = {
        "payment_id": str(payment or uuid7()),
        "customer_id": str(customer),
        "amount_cents": 3000,
        "currency": "PEN",
    }
    return await shop.push(shop.event("payment.matched", data, moment=moment))
