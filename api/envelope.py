"""Unified response envelope and error handling (World Archive style).

Every endpoint answers with the same JSON shape:

    success:  {"ok": true,  "data": <payload>, "error": null}
    failure:  {"ok": false, "data": null,      "error": {"code", "message", "details"?}}

HTTP status codes stay meaningful (200/400/404/405/409/422/500); the
``error.code`` is a stable machine-readable string, ``message`` is
human-readable, ``details`` is optional structured context.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)


class ApiError(Exception):
    """Raised by routes to produce a unified error response."""

    def __init__(self, http_status: int, code: str, message: str,
                 details: Any = None):
        super().__init__(message)
        self.http_status = http_status
        self.code = code
        self.message = message
        self.details = details


def ok(data: Any) -> dict:
    return {"ok": True, "data": data, "error": None}


def fail(http_status: int, code: str, message: str,
         details: Any = None) -> JSONResponse:
    error: dict = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse(
        status_code=http_status,
        content={"ok": False, "data": None, "error": error},
    )


def _error_payload(code: str, message: str, details: Any = None) -> dict:
    error: dict = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return {"ok": False, "data": None, "error": error}


def register_error_handlers(app: FastAPI) -> None:
    """Attach unified-format handlers for every error FastAPI can raise."""

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):  # noqa: ARG001
        return fail(exc.http_status, exc.code, exc.message, exc.details)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request,  # noqa: ARG001
                          exc: StarletteHTTPException):
        code = {
            400: "BAD_REQUEST",
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
            429: "TOO_MANY_REQUESTS",
            500: "INTERNAL_ERROR",
        }.get(exc.status_code, "HTTP_ERROR")
        details = None
        if exc.status_code == 405 and getattr(exc, "headers", None):
            details = {"allow": exc.headers}
        return fail(exc.status_code, code,
                    str(exc.detail) if exc.detail else code, details)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request,  # noqa: ARG001
                                exc: RequestValidationError):
        return fail(422, "VALIDATION_ERROR",
                    "request body or query parameters failed validation",
                    {"errors": exc.errors()})

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception):  # noqa: ARG001
        log.exception("unhandled error while serving %s", request.url.path)
        return fail(500, "INTERNAL_ERROR",
                    f"{type(exc).__name__}: {exc}")
