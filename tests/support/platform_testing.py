import ast
import asyncio
import base64
import json
import os
import secrets
import subprocess
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import asyncpg
import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import SecretStr
from service_kit.db import make_engine
from service_kit.events import EventEnvelope
from service_kit.retention import purge_in_batches

ROOT = Path(__file__).parents[2]
ACCOUNT = "pubsub@test"
INFRASTRUCTURE = {
    "fastapi",
    "sqlalchemy",
    "httpx",
    "google",
    "service_kit",
    "pydantic",
    "starlette",
}


def pem_pair() -> tuple[str, str]:
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private.decode(), public.decode()


def random_key() -> str:
    return base64.b64encode(secrets.token_bytes(32)).decode()


ACCESS_PRIVATE, ACCESS_PUBLIC = pem_pair()
INTERNAL_PRIVATE, INTERNAL_PUBLIC = pem_pair()


def sign(key: str, minutes: int = 10, **claims: Any) -> str:
    now = datetime.now(UTC)
    values = {name: str(v) if isinstance(v, UUID) else v for name, v in claims.items()}
    return jwt.encode(
        values | {"iat": now, "exp": now + timedelta(minutes=minutes)}, key, algorithm="EdDSA"
    )


def branch_token(tenant_id: UUID, branch_id: UUID) -> str:
    return sign(
        ACCESS_PRIVATE,
        iss="identity",
        aud="fidelizacion-branch",
        sub=branch_id,
        tenant_id=tenant_id,
    )


@dataclass(frozen=True)
class Database:
    service: str
    host: str
    port: int

    def url(self, role: str) -> str:
        name = self.service
        return f"postgresql+asyncpg://{name}_{role}:dev_{role}@{self.host}:{self.port}/db_{name}"

    async def connect(self, role: str | None = None, database: str = "") -> asyncpg.Connection:
        return await asyncpg.connect(
            host=self.host,
            port=self.port,
            user=f"{self.service}_{role}" if role else "admin",
            password=f"dev_{role}" if role else "admin",
            database=database or f"db_{self.service}",
        )

    def settings(self) -> dict[str, Any]:
        return {
            "environment": "local",
            "database_url": SecretStr(self.url("app")),
            "customer_database_url": SecretStr(self.url("customer")),
            "pool_size": 20,
            "access_token_public_key": ACCESS_PUBLIC,
            "internal_audience": "internal",
            "internal_service_account": ACCOUNT,
            "internal_public_key": INTERNAL_PUBLIC,
        }


async def _bootstrap(database: Database) -> None:
    connection = await database.connect(database="postgres")
    script = ROOT / "services" / database.service / "bootstrap.sql"
    try:
        for statement in script.read_text(encoding="utf-8").split(";"):
            if statement.strip():
                await connection.execute(statement)
    finally:
        await connection.close()


async def validate_outbox(database: Database) -> None:
    connection = await database.connect()
    rows = await connection.fetch("SELECT DISTINCT ON (payload->>'type') payload FROM outbox")
    await connection.close()
    for row in rows:
        payload = json.loads(row["payload"])
        contract = ROOT / "contracts" / "events" / f"{payload['type']}.v1.json"
        schema = json.loads(contract.read_text(encoding="utf-8"))
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(payload)


@contextmanager
def running_database(service: str) -> Iterator[Database]:
    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:18-alpine", username="admin", password="admin") as server:
        database = Database(
            service, server.get_container_host_ip(), int(server.get_exposed_port(5432))
        )
        asyncio.run(_bootstrap(database))
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT / "services" / service,
            env=os.environ | {f"{service.upper()}_MIGRATION_DATABASE_URL": database.url("owner")},
            check=True,
        )
        yield database
        asyncio.run(validate_outbox(database))


@dataclass
class Tenant:
    client: httpx.AsyncClient
    id: UUID = field(default_factory=uuid7)
    branch_id: UUID = field(default_factory=uuid7)
    staff: dict[str, UUID] = field(
        default_factory=lambda: {"owner": uuid7(), "admin": uuid7(), "cashier": uuid7()}
    )

    @property
    def branch_token(self) -> str:
        return branch_token(self.id, self.branch_id)

    def headers(self, role: str, **extra: Any) -> dict[str, str]:
        claims: dict[str, Any] = {"tenant_id": self.id, "sub": self.staff[role], "role": role}
        if role == "cashier":
            claims["branch_id"] = self.branch_id
        token = sign(ACCESS_PRIVATE, iss="identity", aud="fidelizacion", **(claims | extra))
        return {"Authorization": f"Bearer {token}", "Idempotency-Key": uuid7().hex}

    async def call(
        self, method: str, path: str, role: str | UUID = "admin", body: Any = None, **extra: Any
    ) -> httpx.Response:
        if isinstance(role, UUID):
            token = sign(
                ACCESS_PRIVATE, iss="identity", aud="fidelizacion", sub=role, role="customer"
            )
            headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": uuid7().hex}
        else:
            headers = self.headers(role, **extra)
        return await self.client.request(method, f"/v1{path}", json=body, headers=headers)

    async def ok(self, method: str, path: str, role: str | UUID = "admin", body: Any = None) -> Any:
        response = await self.call(method, path, role, body)
        assert response.is_success, response.text
        return response.json() if response.content else None

    def event(
        self, kind: str, data: dict[str, Any], version: int = 1, moment: datetime | None = None
    ) -> EventEnvelope:
        return EventEnvelope(
            type=kind,
            tenant_id=self.id,
            aggregate_id=uuid7(),
            aggregate_version=version,
            correlation_id=uuid7(),
            occurred_at=moment or datetime.now(UTC),
            data=data,
        )

    async def push(self, event: EventEnvelope) -> str:
        token = sign(
            INTERNAL_PRIVATE,
            iss="https://accounts.google.com",
            aud="internal",
            sub="1",
            email=ACCOUNT,
            email_verified=True,
        )
        data = base64.b64encode(event.model_dump_json().encode()).decode()
        response = await self.client.post(
            "/internal/events",
            json={"message": {"data": data}},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200, response.text
        return str(response.json()["outcome"])


async def assert_protected(client: httpx.AsyncClient, schema: dict[str, Any], public: int) -> None:
    open_routes = []
    for path, operations in schema["paths"].items():
        url = path
        while "{" in url:
            start, end = url.index("{"), url.index("}")
            url = url[:start] + str(uuid7()) + url[end + 1 :]
        for method in operations:
            response = await client.request(method, url)
            if response.status_code != 401:
                open_routes.append((method, path, response.status_code))
    assert len(open_routes) == public, open_routes


def imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {item.name for item in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def assert_layers(root: Path, minimum: int) -> None:
    domain = list((root / "domain").rglob("*.py"))
    files = [*domain, *(root / "application").rglob("*.py")]
    assert len(files) >= minimum
    for path in files:
        for name in imports(path):
            assert name.split(".")[0] not in INFRASTRUCTURE, f"{path}: {name}"
            assert not name.startswith(f"{root.name}.adapters"), f"{path}: {name}"
            outside = path in domain and name.startswith(f"{root.name}.application")
            assert not outside, f"{path}: {name}"


async def assert_rls(database: Database, exempt: set[str]) -> None:
    connection = await database.connect()
    rows = await connection.fetch(
        "SELECT relname FROM pg_class WHERE relkind = 'r' AND NOT (relrowsecurity"
        " AND relforcerowsecurity) AND relnamespace = 'public'::regnamespace"
    )
    await connection.close()
    assert {row["relname"] for row in rows} == {"alembic_version", "inbox", "rate_limit"} | exempt


async def assert_retention(
    admin: asyncpg.Connection, worker_url: str, statements: Sequence[str]
) -> None:
    mark = uuid7().hex
    rows = {
        "outbox": (
            "INSERT INTO outbox (id, tenant_id, topic, payload, created_at, published_at)"
            " SELECT gen_random_uuid(), gen_random_uuid(), $1, '{}', now() - interval '60 days',"
            " CASE WHEN n <= 5 THEN now() - interval '8 days' WHEN n = 6 THEN now() END"
            " FROM generate_series(1, 7) n",
            "topic",
        ),
        "rate_limit": (
            "INSERT INTO rate_limit (bucket, window_start, hits) SELECT n || $1,"
            " extract(epoch FROM now() - make_interval(days => CASE WHEN n <= 5 THEN 3 ELSE 1 END))"
            "::bigint, 1 FROM generate_series(1, 7) n",
            "right(bucket, 32)",
        ),
        "idempotency_key": (
            "INSERT INTO idempotency_key (tenant_id, actor_id, route, key, body_hash, created_at)"
            " SELECT gen_random_uuid(), gen_random_uuid(), 'r', $1, 'h',"
            " now() - make_interval(hours => CASE WHEN n <= 5 THEN 25 ELSE 1 END)"
            " FROM generate_series(1, 7) n",
            "key",
        ),
        "inbox": (
            "INSERT INTO inbox (consumer, event_id, processed_at) SELECT $1, gen_random_uuid(),"
            " now() - make_interval(days => CASE WHEN n <= 5 THEN 31 ELSE 8 END)"
            " FROM generate_series(1, 7) n",
            "consumer",
        ),
    }
    used = {name: row for name, row in rows.items() if any(f" {name} " in s for s in statements)}
    for insert, _ in used.values():
        await admin.execute(insert, mark)
    engine = make_engine(worker_url, 1)
    assert await purge_in_batches(engine, statements, 2) >= 5 * len(used)
    await engine.dispose()
    for name, (_, column) in used.items():
        left = await admin.fetchval(f"SELECT count(*) FROM {name} WHERE {column} = $1", mark)
        assert (name, left) == (name, 2)
        await admin.execute(f"DELETE FROM {name} WHERE {column} = $1", mark)
    worker = await asyncpg.connect(worker_url.replace("+asyncpg", ""))
    pending = uuid7()
    await admin.execute(
        "INSERT INTO outbox (id, tenant_id, topic, payload) VALUES ($1, $1, 't', '{}')", pending
    )
    assert await worker.execute("DELETE FROM outbox WHERE id = $1", pending) == "DELETE 0"
    await admin.execute("DELETE FROM outbox WHERE id = $1", pending)
    await worker.close()
