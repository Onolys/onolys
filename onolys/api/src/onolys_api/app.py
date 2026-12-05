"""App factory. One codebase, SERVICE_MODE=api|worker|combined|voice."""

import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial

from fastapi import APIRouter, Depends, FastAPI
from onolys_engine import ConfigError

from onolys_api.audio.ffmpeg import AudioTools, FfmpegTools
from onolys_api.audio.validate import make_validate_handler
from onolys_api.auth.deps import Authenticator
from onolys_api.email.service import AuthEmailService, make_reset_email_handler
from onolys_api.external.cloud_tasks.queue import InProcessQueue, build_queue
from onolys_api.external.email.firebase_links import AuthLinks, build_auth_links
from onolys_api.external.email.resend import EmailSender, build_email_sender
from onolys_api.external.firebase_auth.verify import GoogleInvokerVerifier
from onolys_api.external.firestore.store import Db
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.external.gcs.local import LocalBlobStore
from onolys_api.external.voice.provider import (
    SystemClock,
    allowed_voices,
    build_voice_adapter,
    load_voice_config,
)
from onolys_api.factory import Adapters, build_adapters, build_db
from onolys_api.flags.service import FlagService
from onolys_api.pipeline.engine import coded_input_error, detection_llm
from onolys_api.pipeline.presets import PresetResolver
from onolys_api.pipeline.run import fail_run_attempt, make_run_handler
from onolys_api.pipeline.start import maybe_start_first_run, start_next_queued
from onolys_api.rating.validate import rating_schema
from onolys_api.routes import audio as audio_routes
from onolys_api.routes import email as auth_email_routes
from onolys_api.routes import me as me_routes
from onolys_api.routes import rating as rating_routes
from onolys_api.routes import runs as run_routes
from onolys_api.routes import sessions as session_routes
from onolys_api.routes import tasks as task_routes
from onolys_api.routes import transcript as transcript_routes
from onolys_api.routes import usage as usage_routes
from onolys_api.routes import voice as voice_routes
from onolys_api.routes.health import make_health_router
from onolys_api.routes.local_blob import make_local_blob_router
from onolys_api.sessions.deletion import make_delete_handler
from onolys_api.sessions.lifecycle import ensure_active
from onolys_api.sessions.state import advance
from onolys_api.sessions.sweep import run_sweep
from onolys_api.tasks.handlers import task_handlers, task_name
from onolys_api.tasks.runner import TaskRunner
from onolys_api.transcription.transcribe import make_transcribe_handler
from onolys_api.utils import log
from onolys_api.utils.api_docs import DESCRIPTION, add_error_responses
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import LOCAL_ENVS
from onolys_api.utils.http import install_http
from onolys_api.voice.service import load_scenarios, make_interview_sweep_handler


@dataclass(frozen=True)
class ServiceMode:
    """Routes and startup work owned by a service."""

    routers: tuple[tuple[APIRouter, bool], ...] = ()
    run_tasks: bool = False
    relay: bool = False
    local_relay: bool = False
    load_presets: Callable[[PresetResolver], object] | None = None


_PUBLIC_ROUTERS = (
    (auth_email_routes.router, False),
    (me_routes.router, False),
    (session_routes.router, True),
    (audio_routes.router, True),
    (rating_routes.router, True),
    (transcript_routes.speakers_router, True),
    (transcript_routes.router, True),
    (run_routes.router, True),
    (run_routes.runs_router, False),
    (usage_routes.router, False),
    (audio_routes.limits_router, False),
    (voice_routes.router, False),
    (voice_routes.interviews_router, True),
)
SERVICE_MODES = {
    "api": ServiceMode(_PUBLIC_ROUTERS, load_presets=PresetResolver.public_names),
    "worker": ServiceMode(
        _PUBLIC_ROUTERS, run_tasks=True, load_presets=PresetResolver.check_keys,
    ),
    "combined": ServiceMode(
        _PUBLIC_ROUTERS, run_tasks=True, local_relay=True,
        load_presets=PresetResolver.check_keys,
    ),
    "voice": ServiceMode(relay=True),
}


def create_app(
    settings: Settings | None = None,
    db: Db | None = None,
    blobs: BlobStore | None = None,
    oidc_verifier: GoogleInvokerVerifier | None = None,
    audio_tools: AudioTools | None = None,
    adapters: Adapters | None = None,
    email_sender: EmailSender | None = None,
    auth_links: AuthLinks | None = None,
) -> FastAPI:
    """Assemble the routes, middleware and dependencies for the selected service mode."""
    settings = settings or Settings.from_env()
    log.configure(settings)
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
    app.state.voice_config = voice_cfg  # the relay reuses it for every connection
    app.state.voices = allowed_voices(voice_cfg)  # what `POST /interviews {voice}` may name
    app.state.scenarios = load_scenarios(voices=app.state.voices)  # fail at startup if invalid
    rating_schema()  # build the rating-card schema from the public engine protocol at startup
    mode = SERVICE_MODES[settings.service_mode]
    enable_relay = mode.relay or (mode.local_relay and settings.env in LOCAL_ENVS)
    # the relay never touches audio blobs: no bucket needed there
    if db is None:
        if blobs is None and mode.relay:
            blobs = LocalBlobStore()
        db = build_db(settings, blobs)
    elif blobs is not None and blobs is not db.blobs:
        db = Db(db.client, blobs)
    app.state.db = db
    app.state.presets = PresetResolver(settings)
    if settings.adapters == "real" and mode.load_presets is not None:
        mode.load_presets(app.state.presets)
    app.state.auth = Authenticator(settings, app.state.db)
    if not mode.relay:  # the relay never gates on a flag
        app.state.flags = FlagService(app.state.db, clock=lambda: app.state.clock())
    queue = build_queue(settings, task_name_fn=task_name)
    app.state.queue = queue
    if mode.run_tasks or (not mode.relay and isinstance(queue, InProcessQueue)):
        app.state.adapters = adapters or build_adapters(settings)
        app.state.runner = TaskRunner(
            app.state.db,
            queue,
            advance=advance,
            fail_run=fail_run_attempt,
            after_release=lambda uid: start_next_queued(
                app.state.db, app.state.queue, app.state.settings, uid
            ),
            handlers=task_handlers(
                validate=make_validate_handler(
                    app.state.db.blobs, audio_tools or FfmpegTools(),
                    app.state.presets.max_audio_s, settings,
                ),
                transcribe=make_transcribe_handler(
                    app.state.db.blobs, app.state.adapters.stt,
                    partial(maybe_start_first_run, settings=settings),
                    settings=settings, coded_input_error=coded_input_error,
                    ensure_active=ensure_active, advance=advance,
                    llm_factory=lambda s: detection_llm(settings, s.preset, s.title),
                ),
                run=make_run_handler(
                    lambda: app.state.adapters.evaluation, settings,
                ),
                delete=make_delete_handler(app.state.db.blobs),
                interview_sweep=make_interview_sweep_handler(settings, lambda: app.state.clock()),
                reset_email=make_reset_email_handler(lambda: app.state.auth_email()),
            ),
        )
        app.state.run_sweep = lambda: run_sweep(
            app.state.db, app.state.db.blobs,
            lambda uid: start_next_queued(
                app.state.db, app.state.queue, app.state.settings, uid
            ),
            lambda uid, sid: maybe_start_first_run(
                app.state.db, app.state.queue, uid, sid, app.state.settings
            ),
            app.state.settings, app.state.clock(),
        ).as_dict()
        if mode.run_tasks and settings.env not in LOCAL_ENVS:
            if settings.worker_url and settings.tasks_sa:
                app.state.oidc = oidc_verifier or GoogleInvokerVerifier(
                    settings.worker_url, settings.tasks_sa
                )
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
    by_id = [Depends(log.bind_session)]  # sets session_id for lines logged during the request

    router.include_router(make_health_router(settings))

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
        app.include_router(voice_routes.relay_router, dependencies=by_id)
    if mode.relay:  # the dedicated relay serves only its socket and a health check
        return app
    # The docs module is dev-only and absent from the wheel and image (pyproject.toml excludes it).
    if settings.env in LOCAL_ENVS and importlib.util.find_spec("onolys_api.routes.dev_docs"):
        from onolys_api.routes.dev_docs import make_docs_router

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
