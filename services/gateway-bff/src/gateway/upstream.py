import asyncio
import random
import time
from dataclasses import dataclass, field

import httpx
from service_kit.context import current_correlation_id
from service_kit.errors import AppError

FAILURES = 5
COOL_DOWN = 15.0


class Unavailable(AppError):
    status = 503
    code = "service_unavailable"


@dataclass
class Breaker:
    failures: int = 0
    open_until: float = 0.0

    def check(self) -> None:
        if time.monotonic() < self.open_until:
            raise Unavailable("Este servicio no responde por ahora")

    def record(self, ok: bool) -> None:
        self.failures = 0 if ok else self.failures + 1
        if self.failures >= FAILURES:
            self.open_until = time.monotonic() + COOL_DOWN
            self.failures = FAILURES - 1


@dataclass
class Upstream:
    client: httpx.AsyncClient
    urls: dict[str, str]
    use_iam: bool
    breakers: dict[str, Breaker] = field(default_factory=dict)
    tokens: dict[str, tuple[str, float]] = field(default_factory=dict)

    async def _iam(self, audience: str) -> str:
        token, until = self.tokens.get(audience, ("", 0.0))
        if time.monotonic() >= until:
            response = await self.client.get(
                "http://metadata.google.internal/computeMetadata/v1/instance/"
                "service-accounts/default/identity",
                params={"audience": audience},
                headers={"Metadata-Flavor": "Google"},
                timeout=5,
            )
            response.raise_for_status()
            token = response.text
            self.tokens[audience] = (token, time.monotonic() + 3000)
        return token

    async def call(
        self,
        service: str,
        method: str,
        path: str,
        headers: dict[str, str],
        content: bytes = b"",
        query: str = "",
    ) -> httpx.Response:
        breaker = self.breakers.setdefault(service, Breaker())
        breaker.check()
        base = self.urls[service]
        sent = headers | {"X-Correlation-Id": str(current_correlation_id())}
        attempts = 2 if method == "GET" else 1
        for attempt in range(1, attempts + 1):
            try:
                if self.use_iam:
                    sent["X-Serverless-Authorization"] = f"Bearer {await self._iam(base)}"
                url = httpx.URL(f"{base}/v1{path}", query=query.encode())
                response = await self.client.request(
                    method, url, headers=sent, content=content, timeout=10
                )
            except httpx.HTTPError as exc:
                breaker.record(False)
                if attempt == attempts:
                    raise Unavailable("Este servicio no responde por ahora") from exc
                await asyncio.sleep(random.uniform(0.05, 0.3))
                continue
            if response.status_code != 503 or "retry-after" not in response.headers:
                breaker.record(response.status_code < 500)
            return response
        raise Unavailable
