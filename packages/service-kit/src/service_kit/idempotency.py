import hashlib
import json
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from service_kit.errors import Conflict


def body_hash(body: dict[str, Any]) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


async def begin_idempotent(
    connection: AsyncConnection, tenant_id: UUID, actor_id: UUID, route: str, key: str, digest: str
) -> dict[str, Any] | None:
    scope = {"tenant_id": tenant_id, "actor_id": actor_id, "route": route, "key": key}
    claimed = await connection.execute(
        text(
            "INSERT INTO idempotency_key (tenant_id, actor_id, route, key, body_hash)"
            " VALUES (:tenant_id, :actor_id, :route, :key, :digest)"
            " ON CONFLICT (tenant_id, actor_id, route, key) DO UPDATE"
            " SET body_hash = excluded.body_hash, response = NULL, created_at = now()"
            " WHERE idempotency_key.created_at < now() - interval '24 hours'"
            " RETURNING key"
        ),
        scope | {"digest": digest},
    )
    if claimed.first() is not None:
        return None
    row = (
        await connection.execute(
            text(
                "SELECT body_hash, response FROM idempotency_key WHERE tenant_id = :tenant_id"
                " AND actor_id = :actor_id AND route = :route AND key = :key"
            ),
            scope,
        )
    ).one()
    if row.body_hash != digest:
        raise Conflict("La clave de idempotencia ya se usó con otro cuerpo")
    response: dict[str, Any] = row.response
    return response


async def finish_idempotent(
    connection: AsyncConnection,
    tenant_id: UUID,
    actor_id: UUID,
    route: str,
    key: str,
    response: dict[str, Any],
) -> None:
    await connection.execute(
        text(
            "UPDATE idempotency_key SET response = CAST(:response AS jsonb)"
            " WHERE tenant_id = :tenant_id AND actor_id = :actor_id AND route = :route"
            " AND key = :key"
        ),
        {
            "tenant_id": tenant_id,
            "actor_id": actor_id,
            "route": route,
            "key": key,
            "response": json.dumps(response, default=str),
        },
    )


class Ledger(Protocol):
    async def replay(
        self, tenant_id: UUID, actor_id: UUID, route: str, key: str, digest: str
    ) -> dict[str, Any] | None: ...
    async def remember(
        self, tenant_id: UUID, actor_id: UUID, route: str, key: str, response: dict[str, Any]
    ) -> None: ...


async def run_once[S: Ledger, T: BaseModel](
    scope: AbstractAsyncContextManager[S],
    tenant_id: UUID,
    actor_id: UUID,
    route: str,
    key: str,
    digest: str,
    output: type[T],
    operation: Callable[[S], Awaitable[object]],
) -> T:
    async with scope as store:
        stored = await store.replay(tenant_id, actor_id, route, key, digest)
        if stored is not None:
            return output.model_validate(stored)
        result = output.model_validate(await operation(store))
        await store.remember(tenant_id, actor_id, route, key, result.model_dump(mode="json"))
        return result
