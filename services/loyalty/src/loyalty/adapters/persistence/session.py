import json
from datetime import datetime
from typing import Any
from uuid import UUID, uuid7

from service_kit.context import current_correlation_id
from service_kit.repository import TenantSession


class LoyaltySession(TenantSession):
    topic = "loyalty-events"

    async def consume_token(self, jti: UUID, expires_at: datetime) -> bool:
        result = await self._run(
            "INSERT INTO used_token (jti, tenant_id, expires_at)"
            " VALUES (:jti, :tenant_id, :expires_at) ON CONFLICT DO NOTHING",
            jti=jti,
            expires_at=expires_at,
        )
        return result.rowcount == 1

    async def audit(
        self,
        actor_id: UUID,
        action: str,
        object_id: UUID,
        details: dict[str, Any] | None = None,
    ) -> None:
        await self._run(
            "INSERT INTO audit_log (id, tenant_id, actor_id, action, object_id, details,"
            " correlation_id) VALUES (:id, :tenant_id, :actor_id, :action, :object_id,"
            " CAST(:details AS jsonb), :correlation_id)",
            id=uuid7(),
            actor_id=actor_id,
            action=action,
            object_id=object_id,
            details=json.dumps(details or {}),
            correlation_id=current_correlation_id(),
        )
