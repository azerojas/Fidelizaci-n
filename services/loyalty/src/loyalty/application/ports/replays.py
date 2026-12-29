from datetime import datetime
from typing import Any, Protocol
from uuid import UUID


class Replays(Protocol):
    async def consume_token(self, jti: UUID, expires_at: datetime) -> bool: ...
    async def replay(
        self, tenant_id: UUID, actor_id: UUID, route: str, key: str, digest: str
    ) -> dict[str, Any] | None: ...
    async def remember(
        self, tenant_id: UUID, actor_id: UUID, route: str, key: str, response: dict[str, Any]
    ) -> None: ...
