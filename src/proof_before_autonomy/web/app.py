"""Application factory, request guards and error handling."""

from __future__ import annotations

import logging
import traceback
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from proof_before_autonomy import __version__
from proof_before_autonomy.access import DEFAULT_ACTOR, PermissionDeniedError
from proof_before_autonomy.config import Settings
from proof_before_autonomy.domain.screening import IntakeRejectedError
from proof_before_autonomy.fhir import BundleError, operation_outcome
from proof_before_autonomy.service import (
    ConflictError,
    InvalidRequestError,
    NotFoundError,
    Service,
)
from proof_before_autonomy.web import api, pages

_log = logging.getLogger("proof_before_autonomy")

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "font-src 'self'; "
        "connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
}

#: The generated API reference page loads its viewer from a CDN, so it cannot use
#: the strict policy above. It shows documentation only and handles no case data.
_DOCS_PATHS = {"/api/docs"}


class RequestGuard:
    """Reject oversized bodies and cross-site writes; add headers; contain crashes.

    Plain ASGI, so the size limit applies to the bytes actually received and not
    just to a Content-Length header that a client can omit or falsify.
    """

    def __init__(self, app: ASGIApp, max_body_bytes: int) -> None:
        self.app, self.max_body_bytes = app, max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request, started = Request(scope), False

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                if scope["path"] not in _DOCS_PATHS:
                    extra = [(k.lower().encode(), v.encode()) for k, v in SECURITY_HEADERS.items()]
                    message["headers"] = [*message["headers"], *extra]
            await send(message)

        if request.method not in {"GET", "HEAD", "OPTIONS"} and self._is_cross_site(request):
            response = _problem(
                request,
                403,
                "CROSS_SITE_REQUEST",
                "This request came from another site.",
                "Open the page directly and try again.",
            )
            await response(scope, receive, send_with_headers)
            return

        body, more = bytearray(), request.method not in {"GET", "HEAD"}
        while more:
            message = await receive()
            if message["type"] != "http.request":
                return  # The sender hung up. Half a form is not a decision.
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > self.max_body_bytes:
                response = _problem(
                    request,
                    413,
                    "TOO_LARGE",
                    f"The request is larger than {self.max_body_bytes // 1024} KB.",
                    "Send fewer or shorter documents.",
                )
                await response(scope, receive, send_with_headers)
                return
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if replayed:
                return await receive()
            replayed = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        try:
            await self.app(scope, replay, send_with_headers)
        except Exception as error:
            # Log where it broke, not the message: that can contain document text.
            where = "".join(traceback.format_tb(error.__traceback__))
            _log.error("%s on %s\n%s", type(error).__name__, scope["path"], where)
            if started:
                return
            response = _problem(
                request,
                500,
                "INTERNAL_ERROR",
                "Something went wrong. No decision was made.",
                "Try again. If it keeps happening, a person should review the case.",
            )
            await response(scope, receive, send_with_headers)

    @staticmethod
    def _is_cross_site(request: Request) -> bool:
        origin = request.headers.get("origin")
        if origin is not None:
            return urlsplit(origin).netloc != request.headers.get("host")
        return request.headers.get("sec-fetch-site", "same-origin") == "cross-site"


class _Assets(StaticFiles):
    """Fonts are kept for a day, so headings do not change shape while a page loads.
    Styles and scripts are checked every time, so an upgrade shows at once."""

    def file_response(self, full_path: Any, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(full_path, *args, **kwargs)
        font = str(full_path).endswith(".woff2")
        response.headers["Cache-Control"] = "public, max-age=86400" if font else "no-cache"
        return response


def _problem(request: Request, status: int, code: str, message: str, remedy: str) -> Response:
    """Render one error in the format its caller expects."""
    path, trace_id = request.url.path, uuid.uuid4().hex
    if path.startswith("/fhir"):
        kind = {404: "not-found", 403: "forbidden"}.get(status, "invalid")
        return JSONResponse(operation_outcome(kind, f"{message} {remedy}"), status_code=status)
    if path.startswith("/api"):
        body = {"code": code, "message": message, "remediation": remedy, "trace_id": trace_id}
        return JSONResponse({"error": body}, status_code=status)
    return pages.error_page(request, status, message, remedy)


def _field_errors(error: RequestValidationError | ValidationError) -> str:
    """Describe what is wrong by field, without repeating the submitted value."""
    parts = []
    for item in error.errors()[:3]:
        where = ".".join(str(p) for p in item["loc"] if p not in {"body", "query", "path"})
        parts.append(f"{where or 'request'}: {item['msg']}")
    return "; ".join(parts)


def _install_error_handlers(app: FastAPI) -> None:
    def denied(request: Request, error: Exception) -> Response:
        assert isinstance(error, PermissionDeniedError)
        return _problem(request, 403, "PERMISSION_DENIED", f"{error.actor.name} may not do this.",
                        f"Switch to: {', '.join(error.allowed)}.")  # fmt: skip

    def rejected(request: Request, error: Exception) -> Response:
        assert isinstance(error, IntakeRejectedError)
        return _problem(request, 422, "IDENTIFIER_SHAPED_DATA",
                        f"This looks like real personal data ({', '.join(error.kinds)}). "
                        "Nothing was stored.",
                        "Use synthetic data only.")  # fmt: skip

    def invalid(request: Request, error: Exception) -> Response:
        assert isinstance(error, RequestValidationError | ValidationError)
        return _problem(request, 422, "INVALID_REQUEST", _field_errors(error),
                        "Correct the fields named above and try again.")  # fmt: skip

    def simple(status: int, code: str, remedy: str) -> Any:
        def handler(request: Request, error: Exception) -> Response:
            return _problem(request, status, code, str(error), remedy)

        return handler

    def http_error(request: Request, error: Exception) -> Response:
        assert isinstance(error, HTTPException)
        message = "This page does not exist." if error.status_code == 404 else str(error.detail)
        return _problem(request, error.status_code, "HTTP_ERROR", message, "Check the address.")

    app.add_exception_handler(PermissionDeniedError, denied)
    app.add_exception_handler(IntakeRejectedError, rejected)
    app.add_exception_handler(RequestValidationError, invalid)
    app.add_exception_handler(ValidationError, invalid)
    app.add_exception_handler(NotFoundError, simple(404, "NOT_FOUND", "Check the identifier."))
    app.add_exception_handler(ConflictError, simple(409, "CONFLICT", "Reload and try again."))
    app.add_exception_handler(
        InvalidRequestError, simple(422, "INVALID_REQUEST", "Correct this and try again.")
    )
    app.add_exception_handler(BundleError, simple(400, "INVALID_BUNDLE", "Correct the Bundle."))
    app.add_exception_handler(HTTPException, http_error)


def create_app(settings: Settings | None = None, service: Service | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(
        title="Proof Before Autonomy",
        version=__version__,
        description=(
            "Synthetic prior-authorization reference system. Not for production, not certified. "
            "The system recommends; a person decides."
        ),
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.service = service or Service(settings)
    app.state.service.seed(DEFAULT_ACTOR)
    app.mount("/static", _Assets(directory=Path(__file__).with_name("static")), name="static")
    app.include_router(api.router)
    app.include_router(api.fhir_router)
    app.include_router(pages.router)
    _install_error_handlers(app)
    app.add_middleware(RequestGuard, max_body_bytes=settings.max_body_bytes)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
    return app
