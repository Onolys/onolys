"""Shared HTTP middleware, client metadata and contract error responses."""

import logging
import re
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from onolys_api import logs
from onolys_api.config import Settings
from onolys_api.constants import LOCAL_ENVS
from onolys_api.data.local_blobs import LOCAL_BLOB_ROUTE
from onolys_api.data.models import ClientInfo
from onolys_api.errors import ApiError, ErrorDetail, error_body
from onolys_api.logs import bind, reset, snapshot

_REQUEST_ID_OK = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_CLIENT_VERSION_OK = re.compile(r"^[A-Za-z0-9._+-]{1,64}$")


class RequestIdMiddleware:
    """Honour a sane inbound X-Request-ID, else generate one; echo it on the response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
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


MAX_JSON_BODY_BYTES = (
    1024 * 1024
)  # uploads use signed URLs; the largest JSON body is a 256 KiB card
_NO_STORE_EXEMPT = frozenset({"/v1/healthz", "/v1/docs", "/v1/docs/redoc.standalone.js",
                              "/v1/openapi.json"})  # fmt: skip


def _request_id(scope: Scope) -> str | None:
    return scope.get("state", {}).get("request_id")


class BodyLimitMiddleware:
    """413 `body_too_large` for any API request body over `MAX_JSON_BODY_BYTES`.

    Checked on Content-Length up front and on the bytes actually streamed (chunked bodies).
    The dev-only fake signed-upload route is exempt: real uploads go straight to the bucket.
    """

    def __init__(self, app: ASGIApp, limit: int = MAX_JSON_BODY_BYTES) -> None:
        self.app = app
        self.limit = limit

    async def _reject(self, scope: Scope, send: Send) -> None:
        details: list[ErrorDetail] = [
            {"code": "body_too_large", "message": "Request body is too large."}
        ]
        body = error_body(413, "Request body is too large.", details, _request_id(scope))
        await JSONResponse(body, status_code=413)(scope, _no_receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].startswith(LOCAL_BLOB_ROUTE):
            await self.app(scope, receive, send)
            return
        # The authenticated transcript route rejects oversized streams before parsing;
        # the generic truncation must never expose a valid prefix to persistence.
        if scope["method"] == "PUT" and re.fullmatch(
            r"/v1/sessions/[^/]+/transcript", scope["path"]
        ):
            await self.app(scope, receive, send)
            return
        for k, v in scope["headers"]:
            if k == b"content-length" and v.isdigit() and int(v) > self.limit:
                await self._reject(scope, send)
                return
        seen = 0
        exceeded = False
        replied = False

        async def counting_receive() -> Message:
            nonlocal seen, exceeded
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > self.limit:
                    exceeded = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal replied
            if exceeded:  # whatever the app made of the truncated body, answer 413 once
                if not replied:
                    replied = True
                    await self._reject(scope, send)
                return
            await send(message)

        await self.app(scope, counting_receive, guarded_send)


async def _no_receive() -> Message:
    return {"type": "http.request", "body": b"", "more_body": False}


class NoStoreMiddleware:
    """`Cache-Control: private, no-store` on every /v1 response but health and docs.

    A route's own Cache-Control wins. Errors get it too: harmless, and one rule is simpler.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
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


class RequestLogMiddleware:
    """One content-free line per request: method, route template, status, latency.

    Sits inside `RequestIdMiddleware` so the line carries the request id. The route is the
    template (`/v1/sessions/{id}`), never the concrete path or query string.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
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
            logs.emit(
                "request",
                method=scope.get("method"),
                route=template or "unmatched",
                status=status,
                duration_ms=round((time.perf_counter() - start) * 1000, 1),
                auth_kind=state.get("auth_kind"),
                request_id=state.get("request_id"),
            )


class ContractCORSMiddleware(CORSMiddleware):
    """Disallowed preflights still return a contract error body."""

    def preflight_response(self, request_headers):
        resp = super().preflight_response(request_headers)
        if resp.status_code >= 400:
            return JSONResponse(
                status_code=resp.status_code,
                content=error_body(
                    resp.status_code,
                    "Cross-origin request blocked.",
                    [{"code": "cors_rejected", "message": "CORS preflight rejected."}],
                ),
            )
        return resp


def _rid(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _response(request: Request, status: int, message: str, details: list[ErrorDetail]):
    return JSONResponse(
        status_code=status, content=error_body(status, message, details, _rid(request))
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return _response(request, exc.status, exc.message, exc.details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        known = {
            401: ("unauthenticated", "Authentication required."),
            403: ("forbidden", "Not allowed."),
            404: ("not_found", "Resource not found."),
            405: ("method_not_allowed", "Method not allowed."),
            409: ("conflict", "Conflict."),
            413: ("body_too_large", "Request body too large."),
            415: ("unsupported_media_type", "Unsupported media type."),
            429: ("rate_limited", "Too many requests."),
            503: ("upstream_unavailable", "Service temporarily unavailable."),
            504: ("deadline_exceeded", "The request ran out of time."),
        }
        if exc.status_code == 400:  # undecodable body: same documented 422 as invalid JSON
            return _response(
                request, 422, "Request rejected: invalid parameters.",
                [{"code": "invalid_parameters", "message": "body: invalid parameter"}],
            )  # fmt: skip
        if exc.status_code in known:
            code, message = known[exc.status_code]
        elif exc.status_code >= 500:
            code, message = "internal_error", "Internal server error."
        else:
            code, message = "request_rejected", "Request could not be served."
        return _response(request, exc.status_code, message, [{"code": code, "message": message}])

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        # paths only: pydantic messages can embed input values
        details: list[ErrorDetail] = [
            {
                "code": ("invalid_coded_span" if "coded_span" in e["loc"]
                         else "invalid_parameters"),
                "message": f"{'/'.join(str(p) for p in e['loc'])}: invalid parameter",
            }
            for e in exc.errors()[:5]
        ] or [{"code": "invalid_parameters", "message": "invalid parameter"}]
        return _response(request, 422, "Request rejected: invalid parameters.", details)

    @app.exception_handler(Exception)
    async def _any(request: Request, exc: Exception):
        logs.emit(
            "unhandled_exception", logging.ERROR, exc_class=type(exc).__name__,
            request_id=_rid(request),
        )  # fmt: skip
        message = "Internal server error."
        return _response(request, 500, message, [{"code": "internal_error", "message": message}])


def client_info(request: Request, reported: ClientInfo | None = None) -> ClientInfo:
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
    app.add_middleware(NoStoreMiddleware)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(
        ContractCORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization", "X-API-Key", "Idempotency-Key", "Content-Type", "X-Client-Version",
            # local Mode B only: the browser PUTs the audio to the fake blob route here with the
            # signed upload headers; deployed, the PUT goes to GCS, which answers its own CORS
            *(("x-goog-content-length-range",) if settings.env in LOCAL_ENVS else ()),
        ],  # fmt: skip
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestLogMiddleware)
    app.add_middleware(RequestIdMiddleware)
    register_error_handlers(app)
