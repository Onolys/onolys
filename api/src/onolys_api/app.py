"""App factory. One codebase, SERVICE_MODE=api|worker|combined|voice."""

import logging
import re
import time
import uuid
from datetime import UTC, datetime
from functools import partial

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from onolys_engine import ConfigError
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from onolys_api import logs
from onolys_api.adapters import (
    Adapters,
    build_adapters,
    build_auth_links,
    build_email_sender,
    build_voice_adapter,
)
from onolys_api.adapters.base import AuthLinks, EmailSender
from onolys_api.audio.ffmpeg import AudioTools, FfmpegTools
from onolys_api.audio.validate import make_validate_handler
from onolys_api.auth.deps import Authenticator
from onolys_api.auth.verify import GoogleInvokerVerifier, InvalidToken, TokenVerifier
from onolys_api.config import Settings
from onolys_api.constants import LOCAL_ENVS
from onolys_api.docs import DESCRIPTION, add_error_responses, make_docs_router
from onolys_api.email.service import AuthEmailService, make_reset_email_handler
from onolys_api.errors import ApiError, ErrorDetail, ErrorResponse, error_body
from onolys_api.factory import build_blobs, build_repo
from onolys_api.jobs.first_run import maybe_start_first_run
from onolys_api.jobs.interview_sweep import make_interview_sweep_handler
from onolys_api.jobs.run import make_run_handler
from onolys_api.jobs.worker import HandlerSpec, TaskRunner
from onolys_api.logs import bind, reset
from onolys_api.presets import PresetResolver
from onolys_api.rating import load_schema as load_rating_schema
from onolys_api.repo.base import Repo
from onolys_api.routes import api_key as api_key_routes
from onolys_api.routes import audio as audio_routes
from onolys_api.routes import auth_email as auth_email_routes
from onolys_api.routes import interviews as interview_routes
from onolys_api.routes import rating as rating_routes
from onolys_api.routes import runs as run_routes
from onolys_api.routes import scenarios as scenario_routes
from onolys_api.routes import sessions as session_routes
from onolys_api.routes import speakers as speaker_routes
from onolys_api.routes import tasks as task_routes
from onolys_api.routes import transcript as transcript_routes
from onolys_api.routes import upload_limits as upload_limits_routes
from onolys_api.routes import usage as usage_routes
from onolys_api.sessions.deletion import make_delete_handler
from onolys_api.sessions.lifecycle import ensure_active
from onolys_api.sessions.state import advance
from onolys_api.storage.base import BlobStore
from onolys_api.storage.local import LOCAL_BLOB_ROUTE, LocalBlobStore
from onolys_api.storage.local_routes import make_local_blob_router
from onolys_api.tasks.queue import build_queue
from onolys_api.transcription.transcribe import make_poll_handler, make_transcribe_handler
from onolys_api.voice import relay as voice_relay
from onolys_api.voice.clock import SystemClock
from onolys_api.voice.scenarios import load_scenarios
from onolys_api.voice.select import allowed_voices, load_voice_config

log = logging.getLogger("onolys_api")
_REQUEST_ID_OK = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_CLIENT_VERSION_OK = re.compile(r"^[A-Za-z0-9._+-]{1,64}$")
ERROR_RESPONSES = {"default": {"model": ErrorResponse, "description": "Error"}}


class Healthz(BaseModel):
    status: str = "ok"
    service_mode: str
    code_version: str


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


class _RejectAllOidc:
    def verify(self, token: str) -> str:
        raise InvalidToken


class _NoQueue:
    def enqueue(self, payload, delay_s: float = 0.0) -> None:
        raise RuntimeError("TASKS_QUEUE is not configured")


def create_app(
    settings: Settings | None = None,
    repo: Repo | None = None,
    blobs: BlobStore | None = None,
    token_verifier: TokenVerifier | None = None,
    oidc_verifier: GoogleInvokerVerifier | None = None,
    audio_tools: AudioTools | None = None,
    adapters: Adapters | None = None,
    email_sender: EmailSender | None = None,
    auth_links: AuthLinks | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    logs.configure(settings)
    app = FastAPI(
        title="Onolys API",
        version="0.1.0",
        description=DESCRIPTION,
        openapi_url="/v1/openapi.json" if settings.env in LOCAL_ENVS else None,
        docs_url=None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.clock = lambda: datetime.now(UTC)  # tests replace it
    voice_cfg = load_voice_config()
    app.state.voices = allowed_voices(voice_cfg)  # what `POST /interviews {voice}` may name
    app.state.scenarios = load_scenarios(voices=app.state.voices)  # fail at startup if invalid
    load_rating_schema()  # fail at startup, loudly, if the canonical rating schema is missing
    voice_mode = settings.service_mode == "voice"
    # the relay never touches audio blobs: no bucket needed there
    app.state.blobs = blobs or (LocalBlobStore() if voice_mode else build_blobs(settings))
    app.state.repo = repo or build_repo(settings, app.state.blobs)
    app.state.presets = PresetResolver(settings)
    if settings.adapters == "real" and settings.service_mode in ("worker", "combined"):
        app.state.presets.check_keys()  # the worker runs the LLM: its keys must be there
    elif settings.adapters == "real" and settings.service_mode == "api":
        app.state.presets.public_names()  # load routes now: bad LLM_* fails startup, no keys needed
    app.state.auth = Authenticator(settings, app.state.repo, token_verifier)
    queue = build_queue(settings)
    if queue is not None:
        app.state.queue = queue
    runs_tasks = settings.service_mode in ("worker", "combined")
    if runs_tasks:
        assert queue is not None or settings.service_mode == "worker"
        # worker without TASKS_QUEUE (local only): follow-up tasks have nowhere to go
        app.state.runner = TaskRunner(app.state.repo, queue or _NoQueue())
        app.state.runner.register(
            "validate",
            HandlerSpec(
                make_validate_handler(
                    app.state.blobs,
                    audio_tools or FfmpegTools(),
                    app.state.presets.max_audio_s,
                    settings,
                ),
                step="validate",
            ),
        )
        app.state.adapters = adapters or build_adapters(settings)
        app.state.runner.register(
            "transcribe",
            HandlerSpec(
                make_transcribe_handler(
                    app.state.blobs,
                    app.state.adapters.stt,
                    settings=settings,
                    ensure_active=ensure_active,
                ),
                step="transcribe",
                complete=False,  # the poll that finishes the transcript marks it done
            ),
        )
        app.state.runner.register(
            "transcribe-poll",
            HandlerSpec(
                make_poll_handler(
                    app.state.blobs,
                    app.state.adapters.stt,
                    partial(maybe_start_first_run, settings=settings),
                    settings=settings,
                    ensure_active=ensure_active,
                    advance=advance,
                ),
                step="transcribe",
                claim=False,  # the step record belongs to `transcribe`
            ),
        )
        app.state.runner.register(
            "run",
            HandlerSpec(
                make_run_handler(app.state.blobs, lambda: app.state.adapters.evaluation, settings),
                scope="run",
            ),
        )
        app.state.runner.register(
            "delete", HandlerSpec(make_delete_handler(app.state.blobs), claim=False)
        )
        app.state.runner.register(
            "interview-sweep",
            HandlerSpec(
                make_interview_sweep_handler(settings, lambda: app.state.clock()), claim=False
            ),
        )
        app.state.runner.register(
            "reset-email",  # the durable password-reset send; no session, so no claim
            HandlerSpec(make_reset_email_handler(lambda: app.state.auth_email()), claim=False),
        )
        if settings.env not in LOCAL_ENVS:
            if settings.worker_url and settings.tasks_sa:
                app.state.oidc = oidc_verifier or GoogleInvokerVerifier(
                    settings.worker_url, settings.tasks_sa
                )
            elif settings.service_mode == "combined":
                # tasks run in process (no Cloud Tasks): /tasks/* stays mounted but trusts nobody
                app.state.oidc = _RejectAllOidc()
            else:
                raise ConfigError("WORKER_URL and TASKS_SA are required for the worker")

    if voice_mode:
        app.state.voice_clock = SystemClock()  # tests replace it
        app.state.voice_connections = {}
        app.state.voice_adapter = (
            adapters.voice if adapters is not None else build_voice_adapter(settings)
        )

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

    router = APIRouter(prefix="/v1")
    by_id = [Depends(logs.bind_session)]  # sets session_id for lines logged during the request

    @router.get(
        "/healthz",
        operation_id="getHealthz",
        response_model=Healthz,
        responses=ERROR_RESPONSES,
        tags=["system"],
        summary="Liveness (no auth)",
    )
    async def healthz() -> Healthz:
        return Healthz(service_mode=settings.service_mode, code_version=settings.git_sha)

    if voice_mode:  # the relay serves only its socket and a health check
        app.include_router(router)
        app.include_router(voice_relay.router, dependencies=[Depends(logs.bind_session)])
        return app

    cached: list = []

    def auth_email() -> AuthEmailService:
        """Built on first use: the app starts and serves without Resend or Admin SDK set up."""
        if not cached:
            service = AuthEmailService(
                settings,
                auth_links or build_auth_links(settings),
                email_sender or build_email_sender(settings),
            )
            cached.append(service)
        return cached[0]

    app.state.auth_email = auth_email
    router.include_router(api_key_routes.router)
    router.include_router(auth_email_routes.router)
    router.include_router(session_routes.router, dependencies=by_id)
    router.include_router(audio_routes.router, dependencies=by_id)
    router.include_router(rating_routes.router, dependencies=by_id)
    router.include_router(speaker_routes.router, dependencies=by_id)
    router.include_router(transcript_routes.router, dependencies=by_id)
    router.include_router(run_routes.router, dependencies=by_id)
    router.include_router(run_routes.runs_router)
    router.include_router(usage_routes.router)
    router.include_router(upload_limits_routes.router)
    router.include_router(scenario_routes.router)
    router.include_router(interview_routes.router, dependencies=by_id)
    app.include_router(router)
    if settings.env in LOCAL_ENVS:
        app.include_router(make_docs_router())

    def openapi_with_errors() -> dict:
        if app.openapi_schema is None:
            app.openapi_schema = add_error_responses(FastAPI.openapi(app))
        return app.openapi_schema

    app.openapi = openapi_with_errors  # type: ignore[method-assign]
    if runs_tasks:
        app.include_router(task_routes.router)  # /tasks/{kind}: Cloud Tasks only, not in schema
    if isinstance(app.state.blobs, LocalBlobStore):  # serve signed URLs for local-folder storage
        app.include_router(make_local_blob_router(app.state.blobs))
    return app
