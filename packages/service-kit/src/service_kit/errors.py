import logging
from collections.abc import Awaitable, Callable
from uuid import UUID, uuid7

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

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


def install_http_defaults(app: FastAPI, max_body_bytes: int = 65_536) -> None:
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

    @app.middleware("http")
    async def defaults(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        correlation_id = _parse_correlation(request.headers.get("x-correlation-id"))
        set_correlation_id(correlation_id)
        response: Response
        try:
            size = 0
            chunks = []
            async for chunk in request.stream():
                size += len(chunk)
                if size > max_body_bytes:
                    break
                chunks.append(chunk)
            if size > max_body_bytes:
                response = problem(413, "payload_too_large", "Cuerpo demasiado grande")
            else:
                request._body = b"".join(chunks)
                response = await call_next(request)
        except Exception as exc:
            logger.error("unhandled_error", extra={"error_type": type(exc).__name__})
            response = problem(500, "internal_error", "Error interno")
        response.headers["X-Correlation-Id"] = str(correlation_id)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path not in {app.docs_url, app.redoc_url}:
            response.headers.setdefault("Content-Security-Policy", API_CSP)
        logger.info(
            "request",
            extra={"method": request.method, "status": response.status_code},
        )
        return response
