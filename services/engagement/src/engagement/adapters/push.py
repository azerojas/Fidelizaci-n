import asyncio
import json
import logging
from typing import Protocol

from pywebpush import WebPushException, webpush
from requests import RequestException

from engagement.domain.policies import allowed_push_endpoint

logger = logging.getLogger("engagement.push")


class PushSender(Protocol):
    async def send(
        self, endpoint: str, p256dh: str, auth: str, title: str, body: str, ttl: int
    ) -> bool: ...


class WebPushSender:
    def __init__(self, private_key: str, contact: str) -> None:
        self._private_key = private_key
        self._contact = contact

    def _send(self, endpoint: str, p256dh: str, auth: str, payload: str, ttl: int) -> bool:
        try:
            webpush(
                {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}},
                payload,
                vapid_private_key=self._private_key,
                vapid_claims={"sub": self._contact},
                timeout=5,
                ttl=ttl,
            )
        except WebPushException as exc:
            status = exc.response.status_code if exc.response is not None else 0
            logger.warning("push_failed", extra={"status": status})
            return status not in (404, 410)
        except (RequestException, ValueError) as exc:
            logger.warning("push_failed", extra={"error_type": type(exc).__name__})
        return True

    async def send(
        self, endpoint: str, p256dh: str, auth: str, title: str, body: str, ttl: int
    ) -> bool:
        if not allowed_push_endpoint(endpoint):
            return False
        payload = json.dumps({"title": title, "body": body}, ensure_ascii=False)
        return await asyncio.to_thread(self._send, endpoint, p256dh, auth, payload, ttl)
