"""Execute leased eval cells through the public engine and one shared LiteLLM Router."""

import asyncio
import logging
import math
import os
from datetime import UTC, datetime, timedelta
from threading import RLock
from time import monotonic
from uuid import uuid4

import jsonschema
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from google.api_core.exceptions import (
    Aborted,
    DeadlineExceeded,
    ServiceUnavailable,
    TooManyRequests,
)
from onolys_api.external.gcs.blobs import drop, pack
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.log import log_context
from onolys_engine import (
    CLINICIAN_DETECTION_PIPELINE,
    ConfigError,
    Engine,
    EngineError,
    InputError,
    LLMConfig,
    LLMCreditsExhausted,
    LLMError,
    MetricsCollector,
    OutputInvalid,
    RunOptions,
    RunRequest,
    is_transient,
    make_client,
)
from pydantic import BaseModel, ConfigDict, Field

from onolys_eval_backend.constants import (
    CELL_LEASE_S,
    CELL_TIMEOUT_S,
    DETECT_ENGINE,
    DETECTION_SCHEMA,
    DOC_ID_PATTERN,
    REPORT_PREFIX,
    ROUTER_ALLOWED_FAILS,
    ROUTER_COOLDOWN_S,
    ROUTER_INTERNAL_RETRIES,
)
from onolys_eval_backend.errors import failed_update
from onolys_eval_backend.eval_sessions import canonical_sha256, read_transcript
from onolys_eval_backend.logs import emit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tasks")
TRANSIENT_STORAGE = (Aborted, DeadlineExceeded, ServiceUnavailable, TooManyRequests)


def _usage(metrics):
    """Sum model-call tokens and leave total cost unknown if any call lacks a valid cost."""
    fields = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
    rows = metrics.records
    costs = [row.get("cost_usd") for row in rows]
    return {
        "calls": len(rows),
        **{field: sum(max(0, int(row.get(field) or 0)) for row in rows) for field in fields},
        "cost_usd": sum(costs) if all(isinstance(c, (int, float)) and math.isfinite(c)
                                    for c in costs) else None,
    }


def _error_code(error: Exception, *, engine: str) -> ErrorCode:
    """Classify a cell failure and preserve specific codes from the engine."""
    if isinstance(error, (OutputInvalid, jsonschema.ValidationError)):
        return ErrorCode.OUTPUT_INVALID
    if engine == DETECT_ENGINE and isinstance(error, InputError):
        return ErrorCode.SPEAKERS_NOT_SEPARATED
    if isinstance(error, ConfigError):
        return ErrorCode.CONFIGURATION_ERROR
    if isinstance(error, TimeoutError):
        return ErrorCode.DEADLINE_EXCEEDED
    if isinstance(error, LLMCreditsExhausted):
        return ErrorCode.PROVIDER_CREDITS_EXHAUSTED
    if is_transient(error):
        return ErrorCode.UPSTREAM_UNAVAILABLE
    if engine == DETECT_ENGINE and isinstance(error, LLMError):
        return ErrorCode.RUN_FAILED
    if isinstance(error, EngineError):
        return ErrorCode.from_code(getattr(error, "code", None)) or ErrorCode.RUN_FAILED
    return ErrorCode.INTERNAL_ERROR


class CellWorker:
    """Run leased evaluation attempts and publish results only under the current claim."""
    def __init__(self, repository, *, llm_factory=None, engine_loader=Engine.load,
                 clock=lambda: datetime.now(UTC), prices=None):
        self.repository = repository
        self.prices = prices
        self.llm_factory, self.engine_loader, self.clock = llm_factory, engine_loader, clock
        self._router = None
        self._router_lock = RLock()

    @property
    def llm_router(self):
        """Create the provider router on demand so attempts share retry and cooldown state."""
        from litellm import Router

        with self._router_lock:
            if self._router is None:
                self._router = Router(
                    model_list=[], num_retries=ROUTER_INTERNAL_RETRIES,
                    allowed_fails=ROUTER_ALLOWED_FAILS,
                    cooldown_time=ROUTER_COOLDOWN_S,
                )
            return self._router

    def _llm(self, cell):
        """Bind the model client to the cell's pinned route through a shared deployment alias."""
        if self.llm_factory is not None:
            return self.llm_factory(cell)
        from litellm.types.router import Deployment

        route, alias = cell.route_snapshot.route, cell.route_snapshot.alias
        params = {"model": route.litellm_id}
        if route.api_key_env:
            # LiteLLM does not expand environment references in dynamic deployments.
            api_key = os.environ.get(route.api_key_env)
            if not api_key:
                raise ConfigError(f"LLM API key environment variable not set: {route.api_key_env}")
            params["api_key"] = api_key
        with self._router_lock:
            shared = self.llm_router
            shared.add_deployment(Deployment(
                model_name=alias, litellm_params=params, model_info={"id": alias},
            ))
        return make_client(LLMConfig(routes={alias: route}), router=shared)

    async def _code(self, engine, cell, session, transcript, llm, metrics):
        """Run the coding evaluation; return its validated report, usage and run info."""
        schema = engine.output_schema()
        if schema is None:
            raise ConfigError("Evaluation has no output schema")
        request = RunRequest(
            transcript=transcript,
            speaker_map={"subject": session.clinician_speaker},
            change_goal=session.change_goal, language=session.language,
            coded_span=session.coded_span, model=cell.route_snapshot.alias,
            code_version=cell.git_sha,
        )
        result = await engine.run(request, RunOptions(
            llm=llm, metrics=metrics, request_id=cell.cell_id,
            deadline=asyncio.get_running_loop().time() + CELL_TIMEOUT_S,
        ))
        jsonschema.validate(result.output, schema)
        return (result.output, result.run_info.usage.model_dump(mode="json"),
                result.run_info.model_dump(mode="json"))

    async def _detect(self, engine, cell, session, transcript, llm, metrics):
        """Score detection from the role-blind turns against the session's clinician speaker."""
        detection = await engine.detect_clinician(
            transcript.turns, llm=llm, model=cell.route_snapshot.alias,
            model_kind=cell.model_kind, metrics=metrics,
            deadline=monotonic() + CELL_TIMEOUT_S,
        )
        correct = detection.speaker == session.clinician_speaker
        output = {
            "schema": DETECTION_SCHEMA,
            "expected": "clinician",
            "predicted": "clinician" if correct else "client",
            "correct": correct,
            "first_speaker_is": detection.first_speaker_is,
            "model": detection.model,
        }
        if detection.probabilities is not None:
            output["probabilities"] = detection.probabilities
        return output, _usage(metrics), {"metrics": metrics.snapshot()}

    async def _drop_unreferenced(self, cell_id, pointer):
        """Remove an attempt's report blob unless a committed result references it."""
        try:
            current = await asyncio.to_thread(self.repository.get_cell, cell_id)
            if current is not None and current.report_pointer and \
                    current.report_pointer.key == pointer.key:
                return
            await asyncio.to_thread(drop, self.repository.db.blobs, pointer)
        except Exception as error:
            emit(logger, "report_blob_cleanup_failed", logging.WARNING,
                 run_id=cell_id, exc=error)

    async def execute(self, cell_id: str) -> str:
        """Claim an attempt, validate its output, and retry after transient storage errors."""
        repo, owner, now = self.repository, uuid4().hex, self.clock()
        outcome = await asyncio.to_thread(
            repo.claim_cell, cell_id, owner, now, now + timedelta(seconds=CELL_LEASE_S)
        )
        if outcome != "claimed":
            return outcome
        cell, pointer = None, None
        metrics, started = MetricsCollector(), monotonic()
        try:
            cell = await asyncio.to_thread(repo.get_cell, cell_id)
            if cell is None:
                return "missing"
            if cell.lease_owner != owner:
                return "stale"
            fields = {"run_id": cell_id, "eval_run_id": cell.eval_run_id}
            emit(logger, "cell_started", **fields, attempt=cell.attempt)
            try:
                is_detection = cell.engine == DETECT_ENGINE
                pipeline = CLINICIAN_DETECTION_PIPELINE if is_detection else cell.engine
                engine = self.engine_loader(pipeline)
                if is_detection and not engine.should_detect_clinician(None):
                    raise ConfigError(f"pipeline {pipeline!r} has no detection step")
                session = await asyncio.to_thread(repo.get_session, cell.sid)
                if session is None:
                    raise ValueError("Eval session not found")
                transcript = await asyncio.to_thread(read_transcript, repo.db.blobs, session)
                llm = await asyncio.to_thread(self._llm, cell)
                with log_context(**fields):
                    run = self._detect if is_detection else self._code
                    output, usage, run_info = await run(
                        engine, cell, session, transcript, llm, metrics,
                    )
                key = (f"{REPORT_PREFIX}/{cell.cell_id}/{cell.attempt}/"
                       f"{canonical_sha256(output)}.json")
                pointer = await asyncio.to_thread(pack, repo.db.blobs, key, output)
                updates = {
                    "status": "done", "report": None if pointer else output,
                    "report_pointer": pointer.model_dump() if pointer else None,
                    "usage": usage, "error_code": None, "run_info": run_info,
                }
            except TRANSIENT_STORAGE:
                raise
            except Exception as error:
                code = _error_code(error, engine=cell.engine)
                emit(logger, "cell_failed", logging.ERROR, **fields, error_code=code, exc=error)
                updates = {
                    **failed_update(code), "usage": _usage(metrics),
                    "report": None, "report_pointer": None,
                }
            updates["timing"] = {"elapsed_s": round(monotonic() - started, 3)}
            saved = await asyncio.to_thread(
                repo.finish_cell, cell_id, owner, cell.attempt, updates,
                now=self.clock(), prices=self.prices,
            )
            if pointer is not None and not saved:
                await self._drop_unreferenced(cell_id, pointer)
        except TRANSIENT_STORAGE:
            try:
                await asyncio.to_thread(
                    repo.retry_cell, cell_id, owner, cell.attempt if cell else None,
                    _usage(metrics), prices=self.prices,
                )
                # This transaction either released the claim or verified it was already gone.
                # A finish with a lost response can now safely leave its committed blob in place.
                if pointer is not None:
                    await self._drop_unreferenced(cell_id, pointer)
            except TRANSIENT_STORAGE:
                pass  # The bounded sweep recovers an expired lease after an ongoing outage.
            raise
        emit(logger, "cell_finished", **fields, status=updates["status"], saved=bool(saved))
        return updates["status"] if saved else "stale"


class CellTask(BaseModel):
    """Queue payload identifying one evaluation cell by its stored document ID."""
    model_config = ConfigDict(extra="forbid")
    cell_id: str = Field(pattern=f"^{DOC_ID_PATTERN}$")


@router.post("/cell")
async def execute_cell(body: CellTask, request: Request):
    """Run one evaluation cell attempt. Retry when storage is unavailable or the cell is busy."""
    try:
        result = await request.app.state.services.worker.execute(body.cell_id)
    except TRANSIENT_STORAGE:
        return JSONResponse({"status": "retry"}, status_code=503)
    return JSONResponse({"status": result}, status_code=503 if result == "busy" else 200)
