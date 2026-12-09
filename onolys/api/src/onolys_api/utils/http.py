"""Shared HTTP middleware, client metadata and contract error responses."""

import logging
import re
import time
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from onolys_api.utils import log
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    CLIENT_CAPS,
    LOCAL_BLOB_ROUTE,
    LOCAL_ENVS,
    MAX_JSON_BODY_BYTES,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError, ErrorDetail, error_body, error_detail
from onolys_api.utils.log import bind, reset, snapshot
from onolys_api.utils.request_body import BodyLimitMiddleware

_REQUEST_ID_OK = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_CLIENT_VERSION_OK = re.compile(r"^[A-Za-z0-9._+-]{1,64}$")


class RequestIdMiddleware:
    """Honour a sane inbound X-Request-ID, else generate one; echo it on the response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Bind the HTTP request ID and client version until the response finishes."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        rid = ""
        client_version = ""
        for k, v in scope["headers"]:
            if k == b"x-request-id":
                rid = v.decode("latin-1")
            elif k == b"x-client-version":
                client_version = v.decode("latin-1")
        if not _REQUEST_ID_OK.match(rid):
            rid = uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = rid

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message["headers"] if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", rid.encode()))
                message = {**message, "headers": headers}
            await send(message)

        # bound before RequestLogMiddleware (inside us) logs, reset when the request ends
        token = bind(
            session_id=None,  # `bind_session` sets it later; reset below clears it
            request_id=rid,
            client_version=client_version if _CLIENT_VERSION_OK.match(client_version) else None,
        )
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            reset(token)


def _request_id(scope: Scope) -> str | None:
    """Read the identifier assigned by middleware from the ASGI scope."""
    return scope.get("state", {}).get("request_id")


def _body_limit_exempt(scope: Scope) -> bool:
    """Let signed blob PUTs and session transcript PUTs enforce their own size limits."""
    path = scope["path"]
    # Signed uploads and authenticated transcript uploads enforce their own limits.
    return scope["method"] == "PUT" and (
        path.startswith(f"{LOCAL_BLOB_ROUTE}/")
        or re.fullmatch(r"/v1/sessions/[^/]+/transcript", path) is not None
    )


def _body_limit_response(scope: Scope) -> JSONResponse:
    """Reject oversized bodies with a 413 and include the middleware request ID."""
    code = ErrorCode.BODY_TOO_LARGE
    body = error_body(
        code.http_status, code.message, [error_detail(code)], _request_id(scope)
    )
    return JSONResponse(body, status_code=code.http_status)


class RequestLogMiddleware:
    """One content-free line per request: method, route template, status, latency.

    Sits inside `RequestIdMiddleware` so the line carries the request id. The route is the
    template (`/v1/sessions/{id}`), never the concrete path or query string.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Time HTTP requests and record the route and status even on failure."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        status = 500

        async def send_status(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_status)
        finally:
            state = scope.get("state") or {}
            template = getattr(scope.get("route"), "path", None)
            if template and scope["path"].startswith("/v1/") and not template.startswith("/v1"):
                template = "/v1" + template  # FastAPI's included routers drop the outer prefix
            log.emit(
                "request",
                method=scope.get("method"),
                route=template or "unmatched",
                status=status,
                duration_ms=round((time.perf_counter() - start) * 1000, 1),
                request_id=state.get("request_id"),
            )


_NO_STORE_EXEMPT = frozenset({"/v1/healthz", "/v1/docs", "/v1/docs/redoc.standalone.js",
                              "/v1/openapi.json"})  # fmt: skip


class NoStoreMiddleware:
    """`Cache-Control: private, no-store` on every /v1 response but health and docs.

    A route's own Cache-Control wins. Errors get it too: harmless, and one rule is simpler.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Set private no-store on eligible responses without replacing a route's policy."""
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/v1/") or path in _NO_STORE_EXEMPT:
            await self.app(scope, receive, send)
            return

        async def send_no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = message.get("headers", [])
                if not any(k.lower() == b"cache-control" for k, _ in headers):
                    message = {
                        **message,
                        "headers": [*headers, (b"cache-control", b"private, no-store")],
                    }
            await send(message)

        await self.app(scope, receive, send_no_store)


class ContractCORSMiddleware(CORSMiddleware):
    """Disallowed preflights still return a contract error body."""

    def preflight_response(self, request_headers):
        """Keep successful preflights and use the public error format for rejections."""
        resp = super().preflight_response(request_headers)
        if resp.status_code >= 400:
            return JSONResponse(
                status_code=resp.status_code,
                content=error_body(
                    resp.status_code,
                    ErrorCode.CORS_REJECTED.message,
                    [error_detail(ErrorCode.CORS_REJECTED)],
                ),
            )
        return resp


def _rid(request: Request) -> str | None:
    """Read the identifier assigned by middleware if it reached the request state."""
    return getattr(request.state, "request_id", None)


def _response(request: Request, status: int, message: str, details: list[ErrorDetail]):
    """Render a failure as JSON with its HTTP status and the current request ID."""
    return JSONResponse(
        status_code=status, content=error_body(status, message, details, _rid(request))
    )


def register_error_handlers(app: FastAPI) -> None:
    """Install the exception handlers that enforce the public JSON error format."""
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        if exc.detail is not None or exc.exc is not None:
            log.emit(
                "api_error", logging.ERROR if exc.status >= 500 else logging.WARNING,
                status=exc.status, error_code=exc.code, detail=exc.detail, exc_info=exc.exc,
                request_id=_rid(request),
            )  # fmt: skip
        return _response(request, exc.status, exc.message, exc.details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        known = {
            401: ErrorCode.UNAUTHENTICATED,
            403: ErrorCode.FORBIDDEN,
            404: ErrorCode.NOT_FOUND,
            405: ErrorCode.METHOD_NOT_ALLOWED,
            409: ErrorCode.CONFLICT,
            413: ErrorCode.BODY_TOO_LARGE,
            415: ErrorCode.UNSUPPORTED_MEDIA_TYPE,
            429: ErrorCode.RATE_LIMITED,
            503: ErrorCode.UPSTREAM_UNAVAILABLE,
            504: ErrorCode.DEADLINE_EXCEEDED,
        }
        if exc.status_code == 400:  # undecodable body: same documented 422 as invalid JSON
            code = ErrorCode.INVALID_PARAMETERS
            return _response(
                request, code.http_status, code.message, [error_detail(code)]
            )
        if exc.status_code in known:
            code = known[exc.status_code]
        elif exc.status_code >= 500:
            code = ErrorCode.INTERNAL_ERROR
        else:
            code = ErrorCode.REQUEST_REJECTED
        return _response(
            request, exc.status_code, code.message, [error_detail(code)]
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        # locations and error types only: pydantic messages can embed input values, and the
        # last part of an extra key's location is the key itself (arbitrary user text)
        errors = exc.errors()[:5]
        paths = [
            "/".join(
                str(p) for p in (e["loc"][:-1] if e["type"] == "extra_forbidden" else e["loc"])
            ) + f" ({e['type']})"
            for e in errors
        ]
        log.emit(
            "request_invalid", logging.WARNING, status=422, request_id=_rid(request),
            detail=f"{len(exc.errors())} invalid: {'; '.join(paths)}",
        )  # fmt: skip
        codes = dict.fromkeys(
            ErrorCode.INVALID_CODED_SPAN if "coded_span" in e["loc"]
            else ErrorCode.INVALID_PARAMETERS
            for e in errors
        )
        details: list[ErrorDetail] = [error_detail(c) for c in codes] or [
            error_detail(ErrorCode.INVALID_PARAMETERS)
        ]
        code = ErrorCode.INVALID_PARAMETERS
        return _response(request, code.http_status, code.message, details)

    @app.exception_handler(Exception)
    async def _any(request: Request, exc: Exception):
        log.emit(
            "unhandled_exception", logging.ERROR, exc_class=type(exc).__name__,
            request_id=_rid(request),
        )  # fmt: skip
        code = ErrorCode.INTERNAL_ERROR
        return _response(
            request, code.http_status, code.message, [error_detail(code)]
        )


_CONTROL = dict.fromkeys([*range(32), 127])  # str.translate table: drop control characters


class ClientInfo(BaseModel):
    """What produced a session or interview. Client-reported, so every field is
    optional and sanitized, never rejected: non-strings become absent, control characters are
    stripped, and values are cut to a cap. Unknown keys are ignored."""

    web_version: str | None = Field(None, description="Web build id (git SHA, or `dev`)")
    user_agent: str | None = Field(None, description="Browser User-Agent, trimmed to 200 chars")
    recorder_mime: str | None = Field(None, description="MediaRecorder container the web chose")
    audio_engine: str | None = Field(None, description="Web audio engine name and version")

    @field_validator("web_version", "user_agent", "recorder_mime", "audio_engine", mode="before")
    @classmethod
    def _clean(cls, v: Any, info: Any) -> str | None:
        """Strip controls and apply the field length cap, treating blank values as absent."""
        if not isinstance(v, str):
            return None
        out = v.translate(_CONTROL).strip()[: CLIENT_CAPS[info.field_name]]
        return out or None


def client_info(request: Request, reported: ClientInfo | None = None) -> ClientInfo:
    """Use request headers for browser version and user agent when available."""
    body = reported or ClientInfo()
    bound = snapshot().get("client_version")  # validated and bound by RequestIdMiddleware
    return ClientInfo(
        web_version=bound or body.web_version,
        user_agent=request.headers.get("user-agent") or body.user_agent,
        recorder_mime=body.recorder_mime,
        audio_engine=body.audio_engine,
    )


def install_http(app: FastAPI, settings: Settings) -> None:
    """Install the shared stack in request/logging/dependency order for every service."""
    app.add_middleware(
        BodyLimitMiddleware,
        limit=MAX_JSON_BODY_BYTES,
        reject=_body_limit_response,
        exempt=_body_limit_exempt,
    )
    app.add_middleware(NoStoreMiddleware)
    app.add_middleware(
        ContractCORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization", "Idempotency-Key", "Content-Type", "X-Client-Version",
            # local Mode B only: the browser PUTs the audio to the fake blob route here with the
            # signed upload headers; deployed, the PUT goes to GCS, which answers its own CORS
            *(("x-goog-content-length-range",) if settings.env in LOCAL_ENVS else ()),
        ],  # fmt: skip
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestLogMiddleware)
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)
