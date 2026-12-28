import logging

import httpx

logger = logging.getLogger("identity.human_check")

URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


class TurnstileCheck:
    def __init__(self, client: httpx.AsyncClient, secret: str) -> None:
        self._client = client
        self._secret = secret

    async def passes(self, token: str, ip: str) -> bool:
        data = {"secret": self._secret, "response": token, "remoteip": ip}
        try:
            response = await self._client.post(URL, data=data, timeout=5)
            response.raise_for_status()
            return response.json().get("success") is True
        except (httpx.HTTPError, ValueError) as exc:
            logger.error("turnstile_failed", extra={"error_type": type(exc).__name__})
            return False


class LocalCheck:
    async def passes(self, token: str, ip: str) -> bool:
        return True
