from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import CursorResult, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from service_kit.context import current_correlation_id
from service_kit.db import scoped_transaction
from service_kit.events import EventEnvelope
from service_kit.idempotency import begin_idempotent, finish_idempotent
from service_kit.messaging import append_outbox, claim_inbox


class SqlSession:
    topic = ""

    def __init__(self, connection: AsyncConnection) -> None:
        self._connection = connection

    async def _run(self, sql: str, **params: Any) -> CursorResult[Any]:
        return await self._connection.execute(text(sql), params)

    async def replay(
        self, tenant_id: UUID, actor_id: UUID, route: str, key: str, digest: str
    ) -> dict[str, Any] | None:
        return await begin_idempotent(self._connection, tenant_id, actor_id, route, key, digest)

    async def remember(
        self, tenant_id: UUID, actor_id: UUID, route: str, key: str, response: dict[str, Any]
    ) -> None:
        await finish_idempotent(self._connection, tenant_id, actor_id, route, key, response)

    async def _audit(
        self, tenant_id: UUID | None, actor_id: UUID, action: str, object_id: UUID
    ) -> None:
        await self._run(
            "INSERT INTO audit_log (id, tenant_id, actor_id, action, object_id, correlation_id)"
            " VALUES (:id, :tenant_id, :actor, :action, :object, :correlation)",
            id=uuid7(),
            tenant_id=tenant_id,
            actor=actor_id,
            action=action,
            object=object_id,
            correlation=current_correlation_id(),
        )

    async def _publish(
        self,
        tenant_id: UUID,
        kind: str,
        aggregate_id: UUID,
        version: int,
        data: dict[str, Any],
        causation_id: UUID | None = None,
    ) -> None:
        await append_outbox(
            self._connection,
            self.topic,
            EventEnvelope(
                type=kind,
                tenant_id=tenant_id,
                aggregate_id=aggregate_id,
                aggregate_version=version,
                correlation_id=current_correlation_id(),
                causation_id=causation_id,
                data=data,
            ),
        )


class TenantSession(SqlSession):
    def __init__(self, connection: AsyncConnection, tenant_id: UUID) -> None:
        super().__init__(connection)
        self.tenant_id = tenant_id

    async def _run(self, sql: str, **params: Any) -> CursorResult[Any]:
        return await super()._run(sql, **({"tenant_id": self.tenant_id} | params))

    async def lock(self, name: str) -> None:
        await self._run(
            "SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))",
            name=f"{self.tenant_id}:{name}",
        )


class SqlRepository(TenantSession):
    async def claim_event(self, event_id: UUID) -> bool:
        return await claim_inbox(self._connection, self.topic, event_id)

    async def audit(self, actor_id: UUID, action: str, object_id: UUID) -> None:
        await self._audit(self.tenant_id, actor_id, action, object_id)

    async def emit(self, kind: str, aggregate_id: UUID, version: int, data: dict[str, Any]) -> None:
        await self._publish(self.tenant_id, kind, aggregate_id, version, data)


def tenant_scope[S: TenantSession](
    kind: type[S], engine: AsyncEngine
) -> Callable[[UUID], AbstractAsyncContextManager[S]]:
    @asynccontextmanager
    async def scope(tenant_id: UUID) -> AsyncIterator[S]:
        async with scoped_transaction(engine, "app.tenant_id", tenant_id) as connection:
            yield kind(connection, tenant_id)

    return scope
