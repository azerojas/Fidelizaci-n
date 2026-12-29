import logging
import random
from uuid import UUID, uuid7

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from service_kit.context import current_correlation_id, set_correlation_id

logger = logging.getLogger("service_kit.http")

SECURITY_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
API_CSP = "default-src 'none'; frame-ancestors 'none'"


class AppError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, detail: str = "") -> None:
        super().__init__(detail)
        self.detail = detail


class Unauthorized(AppError):
    status = 401
    code = "unauthorized"


class Forbidden(AppError):
    status = 403
    code = "forbidden"


class NotFound(AppError):
    status = 404
    code = "not_found"


class Conflict(AppError):
    status = 409
    code = "conflict"


class Unprocessable(AppError):
    status = 422
    code = "unprocessable"


class PayloadTooLarge(AppError):
    status = 413
    code = "payload_too_large"


class TooManyRequests(AppError):
    status = 429
    code = "too_many_requests"

    def __init__(self, retry_after: int) -> None:
        super().__init__("Demasiadas solicitudes")
        self.retry_after = retry_after


def problem(
    status: int,
    code: str,
    detail: str,
    extra: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, object] = {
        "type": f"urn:fidelizacion:error:{code}",
        "title": code,
        "status": status,
        "detail": detail,
        "correlation_id": str(current_correlation_id()),
    }
    return JSONResponse(
        body | (extra or {}),
        status_code=status,
        media_type="application/problem+json",
        headers=headers,
    )


def _parse_correlation(raw: str | None) -> UUID:
    try:
        return UUID(raw) if raw else uuid7()
    except ValueError:
        return uuid7()


def overloaded() -> JSONResponse:
    wait = str(random.randint(1, 3))
    detail = "Hay mucha gente a la vez. Vuelve a intentarlo en unos segundos."
    return problem(503, "overloaded", detail, headers={"Retry-After": wait})


class HttpDefaults:
    def __init__(
        self, app: ASGIApp, max_body_bytes: int, max_active: int, open_pages: frozenset[str]
    ) -> None:
        self._app = app
        self._max_body_bytes = max_body_bytes
        self._max_active = max_active
        self._open_pages = open_pages
        self._active = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        path = scope["path"]
        correlation_id = _parse_correlation(Headers(scope=scope).get("x-correlation-id"))
        set_correlation_id(correlation_id)
        status = 0

        async def reply(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Correlation-Id"] = str(correlation_id)
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if path not in self._open_pages:
                    headers.setdefault("Content-Security-Policy", API_CSP)
            await send(message)

        body = await self._read(receive)
        if body is None:
            return
        try:
            await self._serve(scope, body, receive, reply)
        except Exception as exc:
            logger.error("unhandled_error", extra={"error_type": type(exc).__name__})
            if status:
                raise
            await problem(500, "internal_error", "Error interno")(scope, receive, reply)
        logger.info("request", extra={"method": scope["method"], "status": status})

    async def _serve(self, scope: Scope, body: bytes, receive: Receive, reply: Send) -> None:
        if len(body) > self._max_body_bytes:
            response = problem(413, "payload_too_large", "Cuerpo demasiado grande")
            return await response(scope, receive, reply)
        if self._active >= self._max_active and not scope["path"].startswith("/health/"):
            return await overloaded()(scope, receive, reply)
        self._active += 1
        try:
            await self._app(scope, _replay(body, receive), reply)
        finally:
            self._active -= 1

    async def _read(self, receive: Receive) -> bytes | None:
        body = bytearray()
        while len(body) <= self._max_body_bytes:
            message = await receive()
            if message["type"] == "http.disconnect":
                return None
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        return bytes(body)


def _replay(body: bytes, receive: Receive) -> Receive:
    pending = True

    async def read() -> Message:
        nonlocal pending
        if pending:
            pending = False
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return read


def install_http_defaults(
    app: FastAPI, max_body_bytes: int = 65_536, max_active: int = 200
) -> None:
    async def on_app_error(_: Request, exc: Exception) -> Response:
        assert isinstance(exc, AppError)
        headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else {}
        if isinstance(exc, TooManyRequests):
            headers["Retry-After"] = str(exc.retry_after)
        return problem(exc.status, exc.code, exc.detail, headers=headers)

    async def on_validation(_: Request, exc: Exception) -> Response:
        assert isinstance(exc, RequestValidationError)
        fields = [
            {"field": ".".join(str(part) for part in item["loc"]), "rule": item["type"]}
            for item in exc.errors()
        ]
        return problem(422, "validation_error", "Solicitud inválida", {"errors": fields})

    async def on_http(_: Request, exc: Exception) -> Response:
        assert isinstance(exc, HTTPException)
        return problem(exc.status_code, "http_error", str(exc.detail))

    app.add_exception_handler(AppError, on_app_error)
    app.add_exception_handler(RequestValidationError, on_validation)
    app.add_exception_handler(HTTPException, on_http)

    async def on_pool_exhausted(_: Request, exc: Exception) -> Response:
        logger.warning("pool_exhausted", extra={"error_type": type(exc).__name__})
        return overloaded()

    app.add_exception_handler(PoolTimeout, on_pool_exhausted)
    open_pages = frozenset(path for path in (app.docs_url, app.redoc_url) if path)
    app.add_middleware(
        HttpDefaults, max_body_bytes=max_body_bytes, max_active=max_active, open_pages=open_pages
    )
