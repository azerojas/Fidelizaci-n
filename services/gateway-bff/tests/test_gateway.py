import asyncio
import json
import re

import httpx
import pytest
from gateway.routes_table import ROUTES
from gateway.upstream import Unavailable, Upstream
from gateway_testing import CONTRACTS, SAFE, Backend, build, tokens
from httpx_aiohttp import AiohttpTransport

VERIFY = "/c/v1/auth/otp/verify"


async def login(backend: Backend, client: httpx.AsyncClient) -> httpx.Response:
    backend.answers["POST /v1/auth/otp/verify"] = httpx.Response(200, json=tokens())
    return await client.post(VERIFY, json={}, headers=SAFE)


def test_every_route_exists_in_its_contract() -> None:
    for services in ROUTES.values():
        for service, entries in services.items():
            contract = json.loads((CONTRACTS / f"{service}.json").read_text(encoding="utf-8"))
            known = {
                f"{method.upper()} {re.sub('{.*?}', '{}', path.removeprefix('/v1'))}"
                for path, operations in contract["paths"].items()
                for method in operations
            }
            assert set(entries) <= known, service


async def test_tokens_only_travel_in_protected_cookies() -> None:
    backend = Backend()
    async with build(backend) as client:
        response = await login(backend, client)
        assert "token" not in response.text
        cookies = response.headers.get_list("set-cookie")
        assert len(cookies) == 2
        for item in cookies:
            assert item.startswith("__Host-fid-c-")
            assert all(flag in item for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"))
        await client.get("/c/v1/me/cards")
        assert backend.requests[-1].headers["authorization"].startswith("Bearer ey")
        assert "cookie" not in backend.requests[-1].headers
        assert (await client.get("/c/v1/session")).json()["role"] == "customer"
        assert (await client.get("/b/v1/session")).status_code == 401


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "https://malo.pe", "X-Requested-With": "fidelizacion"},
        {"Origin": SAFE["Origin"]},
    ],
)
async def test_writes_need_trusted_origin(headers: dict[str, str]) -> None:
    backend = Backend()
    async with build(backend) as client:
        for path in (VERIFY, "/c/v1/session/refresh", "/c/v1/session/logout"):
            assert (await client.post(path, json={}, headers=headers)).status_code == 403
    assert backend.requests == []


@pytest.mark.parametrize(
    "path",
    [
        "/c/v1/internal/events",
        "/b/v1/internal/events",
        "/c/v1/programs",
        "/b/v1/me/cards",
        "/c/v1/auth/refresh",
        "/c/v1/me/bookings/../../internal",
        "/c/v1/public/branches/a%2F..%2F..%2Finternal",
    ],
)
async def test_unknown_routes_are_closed(path: str) -> None:
    backend = Backend()
    async with build(backend) as client:
        for method in ("GET", "POST"):
            response = await client.request(method, path, headers=SAFE)
            assert response.status_code == 404
    assert backend.requests == []


async def test_role_must_match_the_app() -> None:
    backend = Backend()
    backend.answers["POST /v1/auth/totp"] = httpx.Response(200, json=tokens("customer"))
    async with build(backend) as client:
        assert (await client.post("/b/v1/auth/totp", json={}, headers=SAFE)).status_code == 401


async def test_refresh_failure_closes_session() -> None:
    backend = Backend()
    async with build(backend) as client:
        await login(backend, client)
        backend.answers["POST /v1/auth/refresh"] = httpx.Response(401, json={})
        response = await client.post("/c/v1/session/refresh", headers=SAFE)
        assert response.status_code == 401
        assert (await client.get("/c/v1/session")).status_code == 401


async def test_device_token_stays_in_the_cookie() -> None:
    backend = Backend()
    backend.answers["POST /v1/auth/devices"] = httpx.Response(
        201, json={"device_id": "1", "device_token": "d" * 43}
    )
    async with build(backend) as client:
        login = {"login_code": "1", "pin": "2", "device_token": "falso"}
        denied = await client.post("/b/v1/auth/cashier", json=login, headers=SAFE)
        assert denied.status_code == 401
        paired = await client.post("/b/v1/auth/devices", json={}, headers=SAFE)
        assert paired.json() == {"device_id": "1"}
        backend.answers["POST /v1/auth/cashier"] = httpx.Response(401, json={})
        await client.post("/b/v1/auth/cashier", json=login, headers=SAFE)
        assert backend.body()["device_token"] == "d" * 43
        broken = await client.post("/b/v1/auth/cashier", content=b"[", headers=SAFE)
        assert broken.status_code == 422


async def test_home_survives_optional_failures() -> None:
    backend = Backend()
    async with build(backend) as client:
        await login(backend, client)
        backend.answers["GET /v1/me/notices"] = httpx.ConnectError("x")
        backend.answers["GET /v1/me/bookings"] = httpx.Response(500)
        home = (await client.get("/c/v1/home")).json()
        assert home == {"profile": [], "cards": [], "notices": None, "bookings": None}


async def test_breaker_opens_only_for_the_failing_service() -> None:
    backend = Backend()
    backend.answers["GET /v1/me/notices"] = httpx.ConnectError("x")
    async with build(backend) as client:
        for _ in range(4):
            assert (await client.get("/c/v1/me/notices")).status_code == 503
        sent = len(backend.requests)
        assert (await client.get("/c/v1/me/notices")).status_code == 503
        assert len(backend.requests) == sent
        assert (await client.get("/c/v1/me/cards")).status_code == 200


async def test_webhook_keeps_body_and_signature() -> None:
    backend = Backend()
    raw = b'{"a":  1}'
    headers = {"X-Signature": "abc", "X-Client-IP": "1.2.3.4", "Cookie": "a=b"}
    async with build(backend) as client:
        url = "/v1/webhooks/notipagos/" + "k" * 43
        assert (await client.post(url, content=raw, headers=headers)).status_code == 200
    sent = backend.requests[-1]
    assert (sent.content, sent.headers["x-signature"]) == (raw, "abc")
    assert sent.headers["x-client-ip"] != "1.2.3.4" and "cookie" not in sent.headers


async def test_logo_keeps_type_and_cache() -> None:
    backend = Backend()
    logo = "/public/logos/0190f0f0-0000-7000-8000-000000000000"
    headers = {"content-type": "image/webp", "cache-control": "public, max-age=1"}
    backend.answers[f"GET /v1{logo}"] = httpx.Response(200, content=b"img", headers=headers)
    async with build(backend) as client:
        for audience in ("c", "b"):
            response = await client.get(f"/{audience}/v1{logo}")
            assert (response.content, response.headers["cache-control"]) == (
                b"img",
                "public, max-age=1",
            )
            assert response.headers["content-type"] == "image/webp"


async def test_busy_service_does_not_open_the_breaker() -> None:
    backend = Backend()
    backend.answers["GET /v1/me/notices"] = httpx.Response(503, headers={"Retry-After": "2"})
    async with build(backend) as client:
        for _ in range(8):
            response = await client.get("/c/v1/me/notices")
            assert (response.status_code, response.headers["retry-after"]) == (503, "2")
    assert len(backend.requests) == 8


async def test_real_transport_reaches_the_service() -> None:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = await reader.readuntil(b"\r\n\r\n")
        assert b"x-correlation-id" in head.lower()
        body = b'[{"ok": true}]'
        size = f"Content-Length: {len(body)}\r\nContent-Type: application/json\r\n\r\n"
        writer.write(b"HTTP/1.1 200 OK\r\n" + size.encode() + body)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server, AiohttpTransport() as transport, httpx.AsyncClient(transport=transport) as c:
        upstream = Upstream(c, {"loyalty": f"http://127.0.0.1:{port}"}, False)
        result = await upstream.call("loyalty", "GET", "/me/cards", {})
        assert result.json() == [{"ok": True}]
        server.close()
        with pytest.raises(Unavailable):
            await upstream.call("loyalty", "GET", "/me/cards", {})
