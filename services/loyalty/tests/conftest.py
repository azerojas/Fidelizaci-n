import asyncio
import base64
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import asyncpg
import httpx
import jwt
import pytest
from fastapi import FastAPI
from loyalty.config import Settings
from loyalty.main import create_app
from loyalty_testing import (
    ACCESS_PUBLIC,
    INTERNAL_PRIVATE,
    INTERNAL_PUBLIC,
    QR_PRIVATE,
    access_token,
)
from pydantic import SecretStr
from service_kit.events import EventEnvelope

SERVICE = Path(__file__).parents[1]
ACCOUNT = "pubsub@test.iam.gserviceaccount.com"


@dataclass(frozen=True)
class Database:
    host: str
    port: int
    admin_user: str
    admin_password: str

    def url(self, role: str) -> str:
        return f"postgresql+asyncpg://loyalty_{role}:dev_{role}@{self.host}:{self.port}/db_loyalty"

    async def admin(self, database: str = "db_loyalty") -> asyncpg.Connection:
        return await asyncpg.connect(
            host=self.host,
            port=self.port,
            user=self.admin_user,
            password=self.admin_password,
            database=database,
        )


async def bootstrap(database: Database) -> None:
    connection = await database.admin("postgres")
    try:
        for statement in (SERVICE / "bootstrap.sql").read_text(encoding="utf-8").split(";"):
            if statement.strip():
                await connection.execute(statement)
    finally:
        await connection.close()


@pytest.fixture(scope="session")
def database() -> Iterator[Database]:
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:18-alpine", username="admin", password="admin") as server:
        result = Database(
            server.get_container_host_ip(), int(server.get_exposed_port(5432)), "admin", "admin"
        )
        asyncio.run(bootstrap(result))
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=SERVICE,
            env=os.environ | {"LOYALTY_MIGRATION_DATABASE_URL": result.url("owner")},
            check=True,
        )
        yield result


@pytest.fixture(scope="session")
async def app(database: Database) -> AsyncIterator[FastAPI]:
    settings = Settings(
        environment="local",
        database_url=SecretStr(database.url("app")),
        customer_database_url=SecretStr(database.url("customer")),
        pool_size=20,
        access_token_issuer="identity",
        access_token_public_key=ACCESS_PUBLIC,
        qr_private_key=SecretStr(QR_PRIVATE),
        internal_audience="loyalty-internal",
        internal_service_account=ACCOUNT,
        internal_public_key=INTERNAL_PUBLIC,
        internal_algorithm="EdDSA",
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture(scope="session")
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as result:
        yield result


@pytest.fixture(scope="session")
async def admin_db(database: Database) -> AsyncIterator[asyncpg.Connection]:
    connection = await database.admin()
    yield connection
    await connection.close()


@dataclass
class Shop:
    client: httpx.AsyncClient
    tenant_id: UUID = field(default_factory=uuid7)
    admin_id: UUID = field(default_factory=uuid7)
    cashier_id: UUID = field(default_factory=uuid7)
    program_id: str = ""
    reward_id: str = ""

    def headers(self, role: str, **extra: Any) -> dict[str, str]:
        subject = self.cashier_id if role == "cashier" else self.admin_id
        token = access_token(
            role, subject, **({"tenant_id": self.tenant_id, "branch_id": uuid7()} | extra)
        )
        return {"Authorization": f"Bearer {token}", "Idempotency-Key": uuid7().hex}

    @staticmethod
    def customer(customer_id: UUID) -> dict[str, str]:
        return {"Authorization": f"Bearer {access_token('customer', customer_id)}"}

    async def setup(self, cost: int = 2, **rule: Any) -> Shop:
        response = await self.client.post(
            "/v1/programs",
            headers=self.headers("admin"),
            json={
                "name": "Café",
                "rule": {"kind": "STAMPS", "max_earnings_per_day": 50} | rule,
            },
        )
        assert response.status_code == 201, response.text
        self.program_id = response.json()["id"]
        response = await self.client.post(
            f"/v1/programs/{self.program_id}/rewards",
            headers=self.headers("admin"),
            json={"name": "Café gratis", "cost": cost},
        )
        assert response.status_code == 201, response.text
        self.reward_id = response.json()["id"]
        return self

    async def card(self, customer_id: UUID) -> str:
        response = await self.client.post("/v1/me/card-token", headers=self.customer(customer_id))
        return str(response.json()["token"])

    async def stamp(self, customer_id: UUID, **extra: Any) -> httpx.Response:
        return await self.client.post(
            "/v1/stamps/manual",
            headers=self.headers("cashier", **extra),
            json={"card_token": await self.card(customer_id), "reason": "Pago en efectivo"},
        )

    async def redemption_token(self, customer_id: UUID) -> httpx.Response:
        return await self.client.post(
            "/v1/me/redemption-tokens",
            headers=self.customer(customer_id),
            json={"reward_id": self.reward_id},
        )

    async def redeem(self, token: str) -> httpx.Response:
        return await self.client.post(
            "/v1/redemptions", headers=self.headers("cashier"), json={"redemption_token": token}
        )

    async def balance(self, customer_id: UUID) -> int:
        response = await self.client.get("/v1/me/cards", headers=self.customer(customer_id))
        assert response.status_code == 200, response.text
        return sum(
            card["balance"] for card in response.json() if card["tenant_id"] == str(self.tenant_id)
        )

    def event(self, kind: str, data: dict[str, Any], event_id: UUID | None = None) -> EventEnvelope:
        return EventEnvelope(
            event_id=event_id or uuid7(),
            type=kind,
            tenant_id=self.tenant_id,
            aggregate_id=UUID(data["payment_id"]),
            aggregate_version=1,
            correlation_id=uuid7(),
            data=data,
        )

    async def push(self, event: EventEnvelope, email: str = ACCOUNT) -> httpx.Response:
        now = datetime.now(UTC)
        token = jwt.encode(
            {
                "iss": "https://accounts.google.com",
                "aud": "loyalty-internal",
                "sub": "1",
                "email": email,
                "email_verified": True,
                "iat": now,
                "exp": now + timedelta(minutes=5),
            },
            INTERNAL_PRIVATE,
            algorithm="EdDSA",
        )
        data = base64.b64encode(event.model_dump_json().encode()).decode()
        return await self.client.post(
            "/internal/events",
            headers={"Authorization": f"Bearer {token}"},
            json={"message": {"data": data, "messageId": "1"}, "subscription": "s"},
        )

    async def pay(self, customer_id: UUID, payment_id: UUID, amount: int = 2_500) -> httpx.Response:
        return await self.push(
            self.event(
                "payment.matched",
                {
                    "payment_id": str(payment_id),
                    "customer_id": str(customer_id),
                    "amount_cents": amount,
                    "currency": "PEN",
                },
            )
        )

    async def refund(self, payment_id: UUID) -> httpx.Response:
        return await self.push(self.event("payment.refunded", {"payment_id": str(payment_id)}))


@pytest.fixture
async def shop(client: httpx.AsyncClient) -> Shop:
    return await Shop(client).setup()


@pytest.fixture
async def other_shop(client: httpx.AsyncClient) -> Shop:
    return await Shop(client).setup()
