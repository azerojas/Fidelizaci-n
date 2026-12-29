import json
from pathlib import Path
from typing import Any

import httpx
from gateway.config import Settings
from gateway.main import create_app
from platform_testing import ACCESS_PRIVATE, ACCESS_PUBLIC, sign

ORIGIN = "https://localhost"
CONTRACTS = Path(__file__).parents[3] / "contracts" / "openapi"
SAFE = {"Origin": ORIGIN, "X-Requested-With": "fidelizacion"}


def tokens(role: str = "customer", **extra: Any) -> dict[str, str]:
    subject = "00000000-0000-0000-0000-000000000001"
    claims = {"iss": "identity", "aud": "fidelizacion", "sub": subject, "role": role} | extra
    return {"access_token": sign(ACCESS_PRIVATE, **claims), "refresh_token": "r" * 43}


class Backend:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.answers: dict[str, httpx.Response | Exception] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.get(
            f"{request.method} {request.url.path}", httpx.Response(200, json=[])
        )
        if isinstance(answer, Exception):
            raise answer
        return answer

    def body(self) -> Any:
        return json.loads(self.requests[-1].content)


def build(backend: Backend) -> httpx.AsyncClient:
    names = ("identity", "loyalty", "payments", "booking", "engagement")
    urls: dict[str, Any] = {f"{name}_url": f"http://{name}" for name in names}
    settings = Settings(
        environment="local",
        allowed_origins=[ORIGIN],
        access_token_public_key=ACCESS_PUBLIC,
        use_iam=False,
        **urls,
    )
    app = create_app(settings, httpx.MockTransport(backend))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN)
