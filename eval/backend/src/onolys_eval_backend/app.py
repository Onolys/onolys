"""Eval app factory: CORS -> user/task auth -> routes, with injectable services."""

import os
from functools import cached_property
from pathlib import Path
from threading import Lock
from typing import Literal, TypedDict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from onolys_api.external.firestore.store import Db
from onolys_api.external.gcs.blobs import BlobStore, build_blobs
from onolys_api.external.stt.providers import FixtureStt, RealStt, load_stt_config, select_stt
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.http import NoStoreMiddleware
from onolys_api.utils.request_body import BodyLimitMiddleware
from onolys_engine import PriceBook
from onolys_engine.support import load_models, load_registry, models_path, resolve_preset
from starlette.middleware.errors import ServerErrorMiddleware
from starlette.types import Scope

from onolys_eval_backend.allowlist import ClaimsVerifier, SubmissionDeadlineMiddleware
from onolys_eval_backend.auth import EvalAuthMiddleware, TokenVerifier
from onolys_eval_backend.compare.cache import CompareCache
from onolys_eval_backend.config import EvalConfig
from onolys_eval_backend.constants import (
    CELLS_COLLECTION,
    MAX_JSON_BODY_BYTES,
    RUNS_COLLECTION,
    SESSIONS_COLLECTION,
    SLOTS_COLLECTION,
    SUBMISSION_START_HEADER,
    UPLOADS_COLLECTION,
)
from onolys_eval_backend.eval_cells import CellOps
from onolys_eval_backend.eval_group import RunOps
from onolys_eval_backend.eval_sessions import SessionOps
from onolys_eval_backend.logs import configure_logging
from onolys_eval_backend.queue import TaskQueue
from onolys_eval_backend.reports import load_reports
from onolys_eval_backend.scheduler.leases import LeaseOps
from onolys_eval_backend.uploads.common import UploadOps


class Ok(TypedDict):
    """The success acknowledgment for health and identity probes."""

    status: Literal["ok"]


def _body_limit_exempt(scope: Scope) -> bool:
    """Let the multipart upload endpoint enforce its own streaming limit."""
    # The multipart endpoint bounds its own stream and closes the parser's spooled files.
    return scope["method"] == "POST" and scope["path"].rstrip("/") == "/v1/uploads"


def _body_limit_response(_scope: Scope) -> JSONResponse:
    """Send the standard 413 error for a request above the body limit."""
    code = ErrorCode.BODY_TOO_LARGE
    return JSONResponse(
        {"error": {"code": code.code, "message": code.message}}, status_code=code.http_status
    )


class FirestoreEvalRepository(UploadOps, RunOps, LeaseOps, CellOps, SessionOps):
    """Shared ownerless data operations with eval-specific transactional decisions."""

    def __init__(self, client, blobs):
        self.client, self.db = client, Db(client, blobs)
        self.uploads = client.collection(UPLOADS_COLLECTION)
        self.runs = client.collection(RUNS_COLLECTION)
        self.slots = client.collection(SLOTS_COLLECTION)
        self.sessions = client.collection(SESSIONS_COLLECTION)
        self.cells = client.collection(CELLS_COLLECTION)


class EvalServices:
    """Hold lazy service dependencies with overrides for local runs and tests."""

    def __init__(
        self, config: EvalConfig, *, queue=None, stt_factory=None, blobs: BlobStore | None = None,
        repository=None, datasets: BlobStore | None = None,
        session_bucket: BlobStore | None = None, worker=None,
    ):
        self.config = config
        self._worker, self._worker_lock = worker, Lock()
        for name, value in {
            "queue": queue, "stt_factory": stt_factory, "blobs": blobs, "repository": repository,
            "datasets": datasets, "session_bucket": session_bucket,
        }.items():
            if value is not None:
                setattr(self, name, value)

    @cached_property
    def prices(self):
        """Cache the shared pricing catalog used to estimate evaluation costs."""
        return PriceBook.from_yaml()

    @cached_property
    def blobs(self) -> BlobStore:
        """Open storage for uploaded media and run artifacts using the configured backend."""
        config = self.config
        return build_blobs(
            bucket=config.session_bucket, project=config.project,
            signer_email=config.blob_signer_email, local=config.is_local,
            local_root=config.fake_blob_dir, local_base_url=config.fake_blob_base_url,
        )

    @cached_property
    def datasets(self) -> BlobStore:
        """Open the dedicated bucket that stores benchmark datasets."""
        return build_blobs(
            bucket=self.config.datasets_bucket, project=self.config.project,
            signer_email=self.config.blob_signer_email,
        )

    @cached_property
    def session_bucket(self) -> BlobStore:
        """Use the same storage adapter for session objects and other run artifacts."""
        return self.blobs

    @cached_property
    def repository(self):
        """Connect to the project's Firestore and bind storage for eval records."""
        from google.cloud import firestore

        return FirestoreEvalRepository(firestore.Client(project=self.config.project), self.blobs)

    @cached_property
    def routes(self):
        """Load the model routing configuration used to execute eval runs."""
        return load_registry(Path(self.config.routes_file))

    @cached_property
    def prod_routes(self):
        """Load production defaults without environment overrides for the preset label."""
        # No env overrides: the label shows what prod's own routes file selects.
        return load_registry(Path(self.config.prod_routes_file), env={})

    @cached_property
    def models(self):
        """Load the model catalog associated with the active route configuration."""
        return load_models(models_path(os.environ, self.config.routes_file))

    @cached_property
    def queue(self):
        """Create the task dispatcher for the configured environment."""
        return TaskQueue(self.config)

    @property
    def worker(self):
        """Initialize the cell processor once, even when requests arrive concurrently."""
        from onolys_eval_backend.cell_worker import CellWorker

        with self._worker_lock:
            if self._worker is None:
                self._worker = CellWorker(self.repository)
            return self._worker

    def stt_params(self, language):
        """Resolve transcription settings from the preset and map Google English to en-US."""
        _, extra = resolve_preset(
            self.config.default_preset, self.routes, {"DEFAULT_PRESET": self.config.default_preset}
        )
        # The shared loader finds the map beside the routes file; a missing map is a ConfigError.
        params = select_stt(
            extra.get("stt"), language, config=load_stt_config(routes_file=self.config.routes_file)
        )
        if params.provider == "google" and params.language == "en":
            return params.model_copy(update={"language": "en-US"})
        return params

    @cached_property
    def _fixture_stt(self):
        """Cache the speech adapter that reads prerecorded transcript fixtures."""
        return FixtureStt()

    @cached_property
    def _real_stt(self):
        """Cache the speech adapter that sends audio to transcription providers."""
        return RealStt()

    def stt_factory(self, provider):
        """Select the cached fixture or provider-backed transcription adapter."""
        with self._worker_lock:
            return self._fixture_stt if provider == "fixture" else self._real_stt


def create_app(
    config: EvalConfig | None = None,
    verifier: ClaimsVerifier | None = None,
    *,
    task_verifier: TokenVerifier | None = None,
    services: object | None = None,
) -> FastAPI:
    """Assemble the eval API with lazy services and separate user and task authentication."""
    from onolys_eval_backend.catalog import router as catalog_router
    from onolys_eval_backend.cell_worker import router as worker_router
    from onolys_eval_backend.engine_changelog import router as engine_changelog_router
    from onolys_eval_backend.errors import install_error_handler
    from onolys_eval_backend.eval_delete import router as delete_router
    from onolys_eval_backend.read_runs import router as read_runs_router
    from onolys_eval_backend.reports_routes import compare_router
    from onolys_eval_backend.runs.preparation import router as preparation_router
    from onolys_eval_backend.runs.routes import router as runs_router
    from onolys_eval_backend.scheduler.tasks import router as scheduler_router
    from onolys_eval_backend.uploads.audio import router as audio_upload_router
    from onolys_eval_backend.uploads.direct import router as direct_upload_router
    from onolys_eval_backend.uploads.status import router as upload_status_router
    from onolys_eval_backend.uploads.transcribe import router as transcribe_router

    if config is None:
        config = EvalConfig()
    configure_logging(config.git_sha or "dev")
    app = FastAPI(title="Onolys eval backend", docs_url=None, redoc_url=None, openapi_url=None)
    # Routers access these through request.app.state; construction performs no cloud I/O.
    app.state.config = config
    app.state.catalog = EvalServices(config)
    app.state.services = services if services is not None else app.state.catalog
    app.state.compare_cache = CompareCache()
    app.state.reports = load_reports()
    app.include_router(compare_router)
    app.include_router(catalog_router)
    app.include_router(engine_changelog_router)
    app.include_router(direct_upload_router)
    app.include_router(audio_upload_router)
    app.include_router(upload_status_router)
    app.include_router(transcribe_router)
    app.include_router(runs_router)
    app.include_router(preparation_router)
    app.include_router(read_runs_router)
    app.include_router(scheduler_router)
    app.include_router(delete_router)
    app.include_router(worker_router)
    install_error_handler(app)
    from onolys_eval_backend.task_dispatch import bind_local_tasks

    bind_local_tasks(app.state.services)

    @app.get("/v1/me")
    async def me() -> Ok:
        return {"status": "ok"}

    @app.get("/healthz")
    async def health() -> Ok:
        return {"status": "ok"}

    app.add_middleware(SubmissionDeadlineMiddleware)
    app.add_middleware(
        BodyLimitMiddleware,
        limit=MAX_JSON_BODY_BYTES,
        reject=_body_limit_response,
        exempt=_body_limit_exempt,
    )
    app.add_middleware(
        EvalAuthMiddleware, config=config, verifier=verifier, task_verifier=task_verifier
    )
    # Generate generic 500s inside CORS and cache layers before the server logs the exception.
    app.add_middleware(ServerErrorMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["authorization", "content-type", SUBMISSION_START_HEADER],
        allow_credentials=False,
    )
    app.add_middleware(NoStoreMiddleware)
    return app
