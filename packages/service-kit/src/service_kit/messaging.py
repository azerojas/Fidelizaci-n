import asyncio
import base64
import json
import logging
import random
from typing import Any, Protocol
from uuid import UUID

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from service_kit.events import EventEnvelope

logger = logging.getLogger("service_kit.messaging")


async def append_outbox(connection: AsyncConnection, topic: str, event: EventEnvelope) -> None:
    await connection.execute(
        text(
            "INSERT INTO outbox (id, tenant_id, topic, payload)"
            " VALUES (:id, :tenant_id, :topic, CAST(:payload AS jsonb))"
        ),
        {
            "id": event.event_id,
            "tenant_id": event.tenant_id,
            "topic": topic,
            "payload": event.model_dump_json(),
        },
    )


async def claim_inbox(connection: AsyncConnection, consumer: str, event_id: UUID) -> bool:
    result = await connection.execute(
        text(
            "INSERT INTO inbox (consumer, event_id) VALUES (:consumer, :event_id)"
            " ON CONFLICT DO NOTHING RETURNING event_id"
        ),
        {"consumer": consumer, "event_id": event_id},
    )
    return result.first() is not None


class EventPublisher(Protocol):
    async def publish(self, topic: str, payload: dict[str, Any]) -> None: ...


class PubSubPublisher:
    METADATA_URL = (
        "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
    )

    def __init__(
        self,
        client: httpx.AsyncClient,
        project: str,
        base_url: str = "https://pubsub.googleapis.com",
        use_metadata_token: bool = True,
        attempts: int = 3,
    ) -> None:
        self._client = client
        self._project = project
        self._base_url = base_url
        self._use_metadata_token = use_metadata_token
        self._attempts = attempts
        self._token = ""
        self._token_until = 0.0

    async def _headers(self) -> dict[str, str]:
        if not self._use_metadata_token:
            return {}
        now = asyncio.get_running_loop().time()
        if now >= self._token_until:
            response = await self._client.get(
                self.METADATA_URL, headers={"Metadata-Flavor": "Google"}, timeout=5
            )
            response.raise_for_status()
            body = response.json()
            self._token = body["access_token"]
            self._token_until = now + float(body["expires_in"]) - 60
        return {"Authorization": f"Bearer {self._token}"}

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        message = {
            "data": base64.b64encode(json.dumps(payload).encode()).decode(),
            "attributes": {"type": payload["type"], "version": str(payload["version"])},
        }
        url = f"{self._base_url}/v1/projects/{self._project}/topics/{topic}:publish"
        for attempt in range(1, self._attempts + 1):
            try:
                response = await self._client.post(
                    url, json={"messages": [message]}, headers=await self._headers(), timeout=5
                )
                if response.status_code != 429 and response.status_code < 500:
                    response.raise_for_status()
                    return
                failure: Exception = httpx.HTTPStatusError(
                    "transient", request=response.request, response=response
                )
            except httpx.TransportError as exc:
                failure = exc
            if attempt == self._attempts:
                raise failure
            await asyncio.sleep(random.uniform(0, 0.2 * 2**attempt))


async def publish_pending(engine: AsyncEngine, publisher: EventPublisher, limit: int = 50) -> int:
    slots = asyncio.Semaphore(10)

    async def send(row: Any) -> UUID | None:
        async with slots:
            try:
                await publisher.publish(row.topic, row.payload)
            except httpx.HTTPError as exc:
                logger.warning(
                    "outbox_publish_failed",
                    extra={"event_id": str(row.id), "error_type": type(exc).__name__},
                )
                return None
        return UUID(str(row.id))

    async with engine.begin() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT id, topic, payload FROM outbox WHERE published_at IS NULL"
                    " ORDER BY created_at, id LIMIT :limit FOR UPDATE SKIP LOCKED"
                ),
                {"limit": limit},
            )
        ).all()
        sent = [item for item in await asyncio.gather(*(send(row) for row in rows)) if item]
        if sent:
            await connection.execute(
                text("UPDATE outbox SET published_at = now() WHERE id = ANY(:ids)"), {"ids": sent}
            )
    return len(sent)


async def outbox_age_seconds(engine: AsyncEngine) -> float:
    async with engine.connect() as connection:
        value = await connection.scalar(
            text(
                "SELECT coalesce(extract(epoch FROM now() - min(created_at)), 0)"
                " FROM outbox WHERE published_at IS NULL"
            )
        )
    return float(value or 0)
