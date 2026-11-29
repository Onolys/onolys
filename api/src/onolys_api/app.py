"""App factory. One codebase, SERVICE_MODE=api|worker|combined|voice."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial

from fastapi import APIRouter, Depends, FastAPI
from onolys_engine import ConfigError
from pydantic import BaseModel

from onolys_api import logs
from onolys_api.audio.ffmpeg import AudioTools, FfmpegTools
from onolys_api.audio.validate import make_validate_handler
from onolys_api.auth.deps import Authenticator
from onolys_api.auth.verify import GoogleInvokerVerifier, InvalidToken, TokenVerifier
from onolys_api.config import Settings
from onolys_api.constants import LOCAL_ENVS
from onolys_api.data.blobs import BlobStore, build_blobs
from onolys_api.data.local_blobs import LocalBlobStore
from onolys_api.data.store import Db
from onolys_api.email.providers import AuthLinks, EmailSender, build_auth_links, build_email_sender
from onolys_api.email.service import AuthEmailService, make_reset_email_handler
from onolys_api.errors import ErrorResponse
from onolys_api.factory import Adapters, build_adapters, build_db
from onolys_api.http import install_http
from onolys_api.pipeline.presets import PresetResolver
from onolys_api.pipeline.run import make_run_handler
from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.rating.validate import rating_schema
from onolys_api.routes import api_key as api_key_routes
from onolys_api.routes import audio as audio_routes
from onolys_api.routes import auth_email as auth_email_routes
from onolys_api.routes import interviews as interview_routes
from onolys_api.routes import rating as rating_routes
from onolys_api.routes import runs as run_routes
from onolys_api.routes import scenarios as scenario_routes
from onolys_api.routes import sessions as session_routes
from onolys_api.routes import speakers as speaker_routes
from onolys_api.routes import transcript as transcript_routes
from onolys_api.routes import upload_limits as upload_limits_routes
from onolys_api.routes import usage as usage_routes
from onolys_api.routes.docs import DESCRIPTION, add_error_responses, make_docs_router
from onolys_api.routes.local_blobs import make_local_blob_router
from onolys_api.sessions.deletion import make_delete_handler
from onolys_api.sessions.lifecycle import ensure_active
from onolys_api.sessions.state import advance
from onolys_api.sessions.sweep import run_sweep
from onolys_api.tasks import routes as task_routes
from onolys_api.tasks.handlers import task_handlers
from onolys_api.tasks.queue import build_queue
from onolys_api.tasks.runner import TaskRunner
from onolys_api.transcription.transcribe import make_poll_handler, make_transcribe_handler
from onolys_api.voice import relay as voice_relay
from onolys_api.voice.clock import SystemClock
from onolys_api.voice.interviews import load_scenarios, make_interview_sweep_handler
from onolys_api.voice.providers import allowed_voices, build_voice_adapter, load_voice_config

ERROR_RESPONSES = {"default": {"model": ErrorResponse, "description": "Error"}}


class Healthz(BaseModel):
    status: str = "ok"
    service_mode: str
    code_version: str


class _RejectAllOidc:
    def verify(self, token: str) -> str:
        raise InvalidToken


class _NoQueue:
    def enqueue(self, payload, delay_s: float = 0.0) -> None:
        raise RuntimeError("TASKS_QUEUE is not configured")


@dataclass(frozen=True)
class ServiceMode:
    """Routes and startup work owned by a service."""

    routers: tuple[tuple[APIRouter, bool], ...] = ()
    run_tasks: bool = False
    in_process: bool = False
    relay: bool = False
    local_relay: bool = False
    load_presets: Callable[[PresetResolver], object] | None = None


_PUBLIC_ROUTERS = (
    (api_key_routes.router, False),
    (auth_email_routes.router, False),
    (session_routes.router, True),
    (audio_routes.router, True),
    (rating_routes.router, True),
    (speaker_routes.router, True),
    (transcript_routes.router, True),
    (run_routes.router, True),
    (run_routes.runs_router, False),
    (usage_routes.router, False),
    (upload_limits_routes.router, False),
    (scenario_routes.router, False),
    (interview_routes.router, True),
)
SERVICE_MODES = {
    "api": ServiceMode(_PUBLIC_ROUTERS, load_presets=PresetResolver.public_names),
    "worker": ServiceMode(
        _PUBLIC_ROUTERS, run_tasks=True, load_presets=PresetResolver.check_keys,
    ),
    "combined": ServiceMode(
        _PUBLIC_ROUTERS, run_tasks=True, in_process=True, local_relay=True,
        load_presets=PresetResolver.check_keys,
    ),
    "voice": ServiceMode(relay=True),
}


def create_app(
    settings: Settings | None = None,
    db: Db | None = None,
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
    rating_schema()  # build the rating-card schema from the public engine protocol at startup
    mode = SERVICE_MODES[settings.service_mode]
    enable_relay = mode.relay or (mode.local_relay and settings.env in LOCAL_ENVS)
    # the relay never touches audio blobs: no bucket needed there
    if db is None:
        blobs = blobs if blobs is not None else (
            LocalBlobStore() if mode.relay else build_blobs(settings)
        )
        db = build_db(settings, blobs)
    elif blobs is not None and blobs is not db.blobs:
        db = Db(db.client, blobs)
    app.state.db = db
    app.state.presets = PresetResolver(settings)
    if settings.adapters == "real" and mode.load_presets is not None:
        mode.load_presets(app.state.presets)
    app.state.auth = Authenticator(settings, app.state.db, token_verifier)
    queue = build_queue(settings)
    if queue is not None:
        app.state.queue = queue
    if mode.run_tasks:
        assert queue is not None or not mode.in_process
        # worker without TASKS_QUEUE (local only): follow-up tasks have nowhere to go
        app.state.adapters = adapters or build_adapters(settings)
        app.state.runner = TaskRunner(
            app.state.db,
            queue or _NoQueue(),
            advance=advance,
            handlers=task_handlers(
                validate=make_validate_handler(
                    app.state.db.blobs, audio_tools or FfmpegTools(),
                    app.state.presets.max_audio_s, settings,
                ),
                transcribe=make_transcribe_handler(
                    app.state.db.blobs, app.state.adapters.stt,
                    settings=settings, ensure_active=ensure_active,
                ),
                poll=make_poll_handler(
                    app.state.db.blobs, app.state.adapters.stt,
                    partial(maybe_start_first_run, settings=settings),
                    settings=settings, ensure_active=ensure_active, advance=advance,
                ),
                run=make_run_handler(
                    app.state.db.blobs, lambda: app.state.adapters.evaluation, settings,
                ),
                delete=make_delete_handler(app.state.db.blobs),
                interview_sweep=make_interview_sweep_handler(settings, lambda: app.state.clock()),
                reset_email=make_reset_email_handler(lambda: app.state.auth_email()),
            ),
        )
        app.state.run_sweep = lambda: run_sweep(
            app.state.db, app.state.db.blobs, app.state.settings, app.state.clock()
        ).as_dict()
        if settings.env not in LOCAL_ENVS:
            if settings.worker_url and settings.tasks_sa:
                app.state.oidc = oidc_verifier or GoogleInvokerVerifier(
                    settings.worker_url, settings.tasks_sa
                )
            elif mode.in_process:
                # tasks run in process (no Cloud Tasks): /tasks/* stays mounted but trusts nobody
                app.state.oidc = _RejectAllOidc()
            else:
                raise ConfigError("WORKER_URL and TASKS_SA are required for the worker")

    if enable_relay:
        app.state.voice_clock = SystemClock()  # tests replace it
        app.state.voice_connections = {}
        app.state.voice_adapter = (
            app.state.adapters.voice if mode.local_relay else (
                adapters.voice if adapters is not None else build_voice_adapter(settings)
            )
        )

    install_http(app, settings)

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

    if not mode.relay:
        cached: list = []

        def auth_email() -> AuthEmailService:
            """Built on first use: serve without Resend or Admin SDK set up."""
            if not cached:
                service = AuthEmailService(
                    settings,
                    auth_links or build_auth_links(settings),
                    email_sender or build_email_sender(settings),
                )
                cached.append(service)
            return cached[0]

        app.state.auth_email = auth_email
        for feature_router, bind_session in mode.routers:
            router.include_router(feature_router, dependencies=by_id if bind_session else [])
    app.include_router(router)
    if enable_relay:
        app.include_router(voice_relay.router, dependencies=by_id)
    if mode.relay:  # the dedicated relay serves only its socket and a health check
        return app
    if settings.env in LOCAL_ENVS:
        app.include_router(make_docs_router())

    def openapi_with_errors() -> dict:
        if app.openapi_schema is None:
            app.openapi_schema = add_error_responses(FastAPI.openapi(app))
        return app.openapi_schema

    app.openapi = openapi_with_errors  # type: ignore[method-assign]
    if mode.run_tasks:
        app.include_router(task_routes.router)  # /tasks/{kind}: Cloud Tasks only, not in schema
    if isinstance(app.state.db.blobs, LocalBlobStore):  # serve signed URLs for local-folder storage
        app.include_router(make_local_blob_router(app.state.db.blobs))
    return app
