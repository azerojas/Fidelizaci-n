import json
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from service_kit.auth import TokenVerifier
from service_kit.errors import Forbidden, Unauthorized, Unprocessable

from gateway.config import Settings

YEAR = 31_536_000
DROPPED = {
    "host",
    "cookie",
    "connection",
    "content-length",
    "transfer-encoding",
    "accept-encoding",
    "x-client-ip",
    "x-correlation-id",
    "x-serverless-authorization",
    "x-forwarded-for",
}


def cookie(audience: str, name: str) -> str:
    return f"__Host-fid-{audience}-{name}"


def set_cookie(response: Response, audience: str, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        cookie(audience, name),
        value,
        max_age=max_age,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def clear_session(response: Response, audience: str) -> None:
    for name in ("access", "refresh"):
        response.delete_cookie(
            cookie(audience, name), path="/", secure=True, httponly=True, samesite="lax"
        )


def relay(source: httpx.Response) -> Response:
    headers = {
        name: source.headers[name]
        for name in ("retry-after", "cache-control", "x-content-type-options")
        if name in source.headers
    }
    return Response(
        source.content,
        source.status_code,
        headers,
        media_type=source.headers.get("content-type"),
    )


def session_view(claims: dict[str, Any]) -> dict[str, Any]:
    view = {name: claims.get(name) for name in ("role", "tenant_id", "branch_id")}
    return view | {"id": claims["sub"], "expires_at": claims["exp"]}


def required_cookie(request: Request, audience: str, name: str, problem: str) -> str:
    token = request.cookies.get(cookie(audience, name))
    if not token:
        raise Unauthorized(problem)
    return token


def with_device(content: bytes, token: str) -> bytes:
    try:
        fields = json.loads(content)
    except ValueError as exc:
        raise Unprocessable("Solicitud inválida") from exc
    if not isinstance(fields, dict):
        raise Unprocessable("Solicitud inválida")
    return json.dumps(fields | {"device_token": token}).encode()


def enrolled(audience: str, body: dict[str, Any]) -> Response:
    response = JSONResponse({"device_id": body["device_id"]}, 201)
    set_cookie(response, audience, "device", body["device_token"], YEAR)
    return response


@dataclass(frozen=True, slots=True)
class Edge:
    config: Settings
    verifier: TokenVerifier

    def client_ip(self, request: Request) -> str:
        direct = request.client.host if request.client else ""
        if self.config.client_ip_header:
            return request.headers.get(self.config.client_ip_header, direct)
        return direct

    def check_origin(self, request: Request) -> None:
        if request.method == "GET":
            return
        trusted = request.headers.get("origin") in self.config.allowed_origins
        if not trusted or request.headers.get("x-requested-with") != "fidelizacion":
            raise Forbidden("Origen no permitido")

    def headers(self, request: Request, audience: str) -> dict[str, str]:
        headers = {"X-Client-IP": self.client_ip(request)}
        for name in ("content-type", "idempotency-key"):
            if value := request.headers.get(name):
                headers[name] = value
        if token := request.cookies.get(cookie(audience, "access")):
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def device_headers(self, request: Request) -> dict[str, str]:
        kept = {
            name: value for name, value in request.headers.items() if name.lower() not in DROPPED
        }
        return kept | {"X-Client-IP": self.client_ip(request)}

    def refresh_call(self, request: Request, token: str) -> tuple[dict[str, str], bytes]:
        headers = {"X-Client-IP": self.client_ip(request), "Content-Type": "application/json"}
        return headers, json.dumps({"refresh_token": token}).encode()

    def open_session(self, audience: str, body: dict[str, Any]) -> Response:
        claims = self.verifier.verify(body["access_token"])
        if (claims["role"] == "customer") != (audience == "c"):
            raise Unauthorized("Credencial inválida")
        response = JSONResponse(session_view(claims))
        set_cookie(response, audience, "access", body["access_token"], 600)
        age = 90 * 86_400 if audience == "c" else 12 * 3600
        set_cookie(response, audience, "refresh", body["refresh_token"], age)
        return response
