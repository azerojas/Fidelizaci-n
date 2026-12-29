import asyncio

import httpx
from fastapi import FastAPI, Request
from service_kit.errors import install_http_defaults
from sqlalchemy.exc import TimeoutError as PoolTimeout


def build() -> tuple[FastAPI, asyncio.Event]:
    app, gate = FastAPI(), asyncio.Event()
    install_http_defaults(app, max_body_bytes=10, max_active=2)

    @app.get("/slow")
    async def slow() -> str:
        await gate.wait()
        return "ok"

    @app.get("/health/live")
    async def live() -> str:
        return "ok"

    @app.get("/pool")
    async def pool() -> str:
        raise PoolTimeout

    @app.get("/broken")
    async def broken() -> str:
        raise RuntimeError("secreto")

    @app.post("/echo")
    async def echo(request: Request) -> str:
        return (await request.body()).decode()

    return app, gate


def client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_extra_requests_are_rejected_and_capacity_returns() -> None:
    app, gate = build()
    async with client(app) as http:
        busy = [asyncio.create_task(http.get("/slow")) for _ in range(2)]
        await asyncio.sleep(0.05)
        rejected = await http.get("/slow")
        assert (rejected.status_code, rejected.json()["title"]) == (503, "overloaded")
        assert 1 <= int(rejected.headers["retry-after"]) <= 3
        assert (await http.get("/health/live")).status_code == 200
        gate.set()
        assert {item.status_code for item in await asyncio.gather(*busy)} == {200}
        assert (await http.get("/slow")).status_code == 200


async def test_exhausted_pool_asks_to_retry() -> None:
    app, _ = build()
    async with client(app) as http:
        for _ in range(3):
            response = await http.get("/pool")
            assert (response.status_code, response.json()["title"]) == (503, "overloaded")
            assert "retry-after" in response.headers


async def test_failures_and_body_limits_keep_the_safe_headers() -> None:
    app, _ = build()
    async with client(app) as http:
        broken = await http.get("/broken")
        large = await http.post("/echo", content=b"x" * 11)
        echoed = await http.post("/echo", content=b"hola")
    assert (broken.status_code, large.status_code, echoed.json()) == (500, 413, "hola")
    assert "secreto" not in broken.text
    for response in (broken, large, echoed):
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["content-security-policy"].startswith("default-src 'none'")
        assert response.headers["x-correlation-id"]
