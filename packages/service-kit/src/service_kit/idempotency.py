import hashlib
import json
from typing import Any
from uuid import UUID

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
