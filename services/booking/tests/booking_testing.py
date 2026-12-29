from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
from booking.domain.models import LIMA
from booking.main import Settings, create_app
from fastapi import FastAPI
from platform_testing import Database, Tenant


def build_app(database: Database) -> FastAPI:
    return create_app(Settings(**database.settings()))


def tomorrow(hour: int = 10, minute: int = 0) -> datetime:
    day = datetime.now(UTC).astimezone(LIMA) + timedelta(days=1)
    return day.replace(hour=hour, minute=minute, second=0, microsecond=0)


@dataclass
class Agenda:
    shop: Tenant
    service_id: str = ""
    resource_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    async def setup(self, deposit: int = 0) -> Agenda:
        service = {
            "name": "Corte",
            "duration_minutes": 30,
            "price_cents": 4000,
            "deposit_cents": deposit,
        }
        self.service_id = (await self.shop.ok("POST", "/services", "admin", service))["id"]
        resource = {
            "name": "Silla 1",
            "branch_id": str(self.shop.branch_id),
            "service_ids": [self.service_id],
        }
        self.resource_id = (await self.shop.ok("POST", "/resources", "admin", resource))["id"]
        items = [{"weekday": day, "opens": "09:00", "closes": "18:00"} for day in range(7)]
        path = f"/resources/{self.resource_id}/openings"
        await self.shop.ok("PUT", path, "admin", {"items": items})
        return self

    def body(self, **values: Any) -> dict[str, Any]:
        return {
            "branch_token": self.shop.branch_token,
            "resource_id": self.resource_id,
            "service_id": self.service_id,
        } | values

    async def book(self, customer: UUID, starts_at: datetime | None = None) -> httpx.Response:
        body = self.body(starts_at=(starts_at or tomorrow()).isoformat())
        return await self.shop.call("POST", "/me/bookings", customer, body)
