"""Centralized exception handling.

Registers FastAPI exception handlers so every error response — validation
failures, HTTP errors, and unexpected exceptions — shares one JSON shape:

    {"error": {"code": "...", "message": "...", "details": {...}}, "request_id": "..."}

`request_id` (added in Phase 7) lets a caller hand support/logs a single
id to correlate an error response with the server-side log lines for
that request — see app/core/request_context.py.

Unexpected exceptions are logged with full detail server-side but never
leak stack traces or internal messages to the client.
"""
import logging

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.request_context import get_request_id

# Registering on Starlette's base HTTPException (rather than fastapi's
# subclass) ensures this handler also catches framework-raised errors —
# e.g. 404 for an unmatched route — not just exceptions application code
# raises via `fastapi.HTTPException`.

logger = logging.getLogger(__name__)


class APIError(HTTPException):
    """Raise from API routes for a specific, named error code.

    Plain fastapi.HTTPException still works and falls back to a generic
    "HTTP_ERROR" code — use this subclass when the client needs to branch
    on a specific machine-readable code (e.g. "UNSUPPORTED_FILE_TYPE").
    """

    def __init__(self, status_code: int, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(status_code=status_code, detail=message)
        self.code = code
        self.details = details or {}


def _error_response(status_code: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {"code": code, "message": message, "details": details or {}},
            "request_id": get_request_id(),
        },
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # exc.errors() can include a raw exception object under ctx["error"]
    # (e.g. when a Pydantic field_validator raises ValueError(msg)) —
    # jsonable_encoder converts that to a plain string; without it,
    # json.dumps blows up on the exception object itself.
    return _error_response(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        code="VALIDATION_ERROR",
        message="Invalid request",
        details={"errors": jsonable_encoder(exc.errors())},
    )


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    if isinstance(exc, APIError):
        logger.warning("API error code=%s status=%d path=%s", exc.code, exc.status_code, request.url.path)
        return _error_response(exc.status_code, exc.code, str(exc.detail), exc.details)
    return _error_response(
        status_code=exc.status_code,
        code="HTTP_ERROR",
        message=str(exc.detail),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception while processing %s %s", request.method, request.url.path)
    return _error_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        code="INTERNAL_SERVER_ERROR",
        message="An unexpected error occurred",
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)


def register_service_unavailable_handler(app: FastAPI, exc_class: type[Exception], code: str) -> None:
    """Map a domain exception to a 503, wherever it's raised.

    Needed for failures that can happen during FastAPI dependency
    resolution (e.g. loading the embedding model) — those run before a
    route's own body, so a route-level try/except can never catch them;
    only an app-wide handler can.
    """

    async def _handler(request: Request, exc: Exception) -> JSONResponse:
        return _error_response(status.HTTP_503_SERVICE_UNAVAILABLE, code, str(exc))

    app.add_exception_handler(exc_class, _handler)
