"""Start evaluations after input arrives, by hand, or by retrying a failed step."""

import logging
from collections.abc import Callable
from uuid import uuid4

from onolys_engine import CodedSpan
from pydantic import BaseModel, ConfigDict, Field

from onolys_api import constants as c
from onolys_api import logs
from onolys_api.audio.rules import CANONICAL_TYPES
from onolys_api.config import Settings
from onolys_api.constants import (
    RUN_START_PROGRESS,
    SESSION_AWAITING_INPUT,
    SESSION_DELETING,
    SESSION_FAILED,
    SESSION_RUNNING,
    SESSION_TRANSCRIBING,
    SESSION_VALIDATING,
    STATE_PROGRESS,
)
from onolys_api.data import docs as data_docs
from onolys_api.data.blobs import BlobStore
from onolys_api.data.models import SessionDoc, SessionError, SessionState, retry_allowed
from onolys_api.data.paths import original_key, staging_key
from onolys_api.data.store import Db, NotFoundError
from onolys_api.errors import ApiError
from onolys_api.pipeline import reservations as pipeline_reservations
from onolys_api.pipeline.engine import validate_coded_input
from onolys_api.pipeline.presets import PresetResolver, UnknownPreset
from onolys_api.sessions import sweep as sessions_sweep
from onolys_api.sessions.creation import SessionRef
from onolys_api.sessions.state import (
    advance,
    check_transition,
    has_final_report,
    invalid_state,
    rating_final,
)
from onolys_api.tasks.errors import kind_for_code
from onolys_api.tasks.queue import TaskPayload, TaskQueue
from onolys_api.usage import limits as caps
from onolys_api.usage.charge import release_once
from onolys_api.usage.limits import LimitDefaults

RERUN_STATES = (SESSION_AWAITING_INPUT,)
RETRY_STATE = {"validate": SESSION_VALIDATING, "transcribe": SESSION_TRANSCRIBING}


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    coded_span: CodedSpan | None = Field(
        None, description="Half-open milliseconds or zero-based turn range; null codes all turns."
    )
    n_runs: int | None = Field(None, ge=1, le=5, description="Default: the session's")
    preset: str | None = Field(None, max_length=64, description="Allowlisted; LLM routes only")


class RunStarted(BaseModel):
    run_id: str
    session: SessionRef


def maybe_start_first_run(
    db: Db, queue: TaskQueue | None, uid: str, sid: str, settings: Settings,
    request_id: str | None = None,
) -> None:  # fmt: skip
    if queue is None:  # nowhere to send the `run` task: leave the session as it is
        logs.emit("first_run_no_queue", logging.ERROR, session_id=sid, request_id=request_id)
        return
    run_id = uuid4().hex
    date = caps.utc_date()
    outcome = start_with_repair(
        db, uid,
        lambda: pipeline_reservations.start_run(db,
            uid, sid, run_id, date, LimitDefaults.from_settings(settings),
            settings.max_active_runs, settings.git_sha, RUN_START_PROGRESS,
            pipeline_reservations.FIRST_RUN,
        ),
    )  # fmt: skip
    if outcome != "started":
        if outcome in ("daily_cap", "concurrent"):
            logs.emit(
                "first_run_held",
                session_id=sid,
                error_code=c.HELD_ERROR_CODE[outcome],
                request_id=request_id,
            )
        return
    try:
        queue.enqueue(
            TaskPayload(kind="run", uid=uid, sid=sid, run_id=run_id, request_id=request_id)
        )
    except Exception as e:
        logs.failed(
            "run_failed", session_id=sid, run_id=run_id, step="run",
            error_code="upstream_unavailable", exc_class=type(e).__name__, request_id=request_id,
        )  # fmt: skip
        data_docs.update_run(
            db, uid, sid, run_id, {"status": "failed", "error": "upstream_unavailable"}
        )
        counted = release_once(db, uid, sid, run_id, True, date)  # refunds unless it was free
        advance(
            db, uid, sid, to=SESSION_FAILED, step=None,
            error=SessionError(
                code="upstream_unavailable", step="run",
                kind=kind_for_code("upstream_unavailable"), counted=counted,
            ),
        )  # fmt: skip


def create_run(
    db: Db, queue: TaskQueue | None, settings: Settings, presets: PresetResolver,
    uid: str, id: str, body: RunRequest, *, retry_max: int | None = None,
    run_id: str | None = None, request_id: str | None = None,
) -> RunStarted:  # fmt: skip
    """The one place runs are created: `POST /runs` (`retry_max=None`) or the run branch of
    `POST /sessions/{id}/retry` (`retry_max` = the cap). A retry re-runs the SAME submission (the
    failed run's preset, n_runs and span) as a new run id; it reserves a unit like a fresh start
    (429 at a cap), and the db transaction counts the retry only when the run starts.
    Callers may supply a run id; otherwise a fresh one is generated.
    """
    s = data_docs.get_session(db, uid, id)
    if s.state == SESSION_DELETING:
        raise NotFoundError()
    retry = retry_max is not None
    if has_final_report(db, uid, id, s.state):
        raise rating_final()
    allowed = (SESSION_FAILED,) if retry else RERUN_STATES
    if s.state not in allowed or not (
        s.transcript_ready and s.speaker_confirmed and s.clinician_speaker
    ):
        raise invalid_state()
    preset, n_runs = s.preset, body.n_runs
    span = s.coded_span
    if retry:
        prior = data_docs.list_runs(db, uid, id)
        if prior:
            preset, n_runs = prior[-1].preset, prior[-1].n_runs
            span = prior[-1].coded_span
    elif body.preset is not None:
        try:
            preset, _ = presets.resolve(body.preset, s.language)
        except UnknownPreset as e:
            raise ApiError.of(422, "invalid_parameters", f"preset: {e}") from None
    if "coded_span" in body.model_fields_set:
        span = body.coded_span
    transcript = data_docs.get_transcript(db, uid, id, "current").transcript
    if transcript is None:
        raise invalid_state()
    validate_coded_input(transcript, span)
    run_id = run_id or uuid4().hex
    date = caps.utc_date()
    # One transaction: state check, cap reservation, run creation, first_run_id and `running`.
    # The loser of a race gets 409 and holds no slot.
    outcome = start_with_repair(
        db, uid,
        lambda: pipeline_reservations.start_run(db,
            uid, id, run_id, date, LimitDefaults.from_settings(settings),
            settings.max_active_runs, settings.git_sha, RUN_START_PROGRESS,
            pipeline_reservations.StartPolicy(
                allowed_states=allowed, n_runs=n_runs, preset=preset,
                coded_span=span.model_dump(exclude_none=True) if span else None,
                retry_max=retry_max,
            ),
        ),
    )  # fmt: skip
    if outcome == "not_ready":
        raise invalid_state()
    if outcome == "daily_cap":
        raise ApiError.of(429, "daily_cap_reached", c.DAILY_MESSAGE, period="day")
    if outcome == "concurrent":
        raise ApiError.of(429, "concurrent_runs", c.CONCURRENT_MESSAGE)
    try:
        if queue is None:
            raise RuntimeError("no queue")
        queue.enqueue(
            TaskPayload(
                kind="run", uid=uid, sid=id, run_id=run_id,
                request_id=request_id,
            )
        )  # fmt: skip
    except Exception as e:
        logs.failed(
            "run_failed", session_id=id, run_id=run_id, step="run",
            error_code="upstream_unavailable", exc_class=type(e).__name__,
            request_id=request_id,
        )  # fmt: skip
        _compensate(db, uid, id, run_id, date)
        advance(
            db, uid, id, to=SESSION_FAILED, step=None,
            error=SessionError(
                code="upstream_unavailable", step="run", kind=kind_for_code("upstream_unavailable")
            ),
        )  # fmt: skip
        raise ApiError.of(503, "upstream_unavailable", "Could not start the run.") from None
    return RunStarted(run_id=run_id, session=SessionRef(id=id, status=SESSION_RUNNING))


def _compensate(db, uid: str, sid: str, run_id: str, date: str) -> None:
    """The run never started: mark it failed and give the slot (and the day's count) back."""
    try:
        data_docs.update_run(
            db, uid, sid, run_id, {"status": "failed", "error": "upstream_unavailable"}
        )
    except NotFoundError:
        pass
    release_once(db, uid, sid, run_id, True, date)


def retry_session(
    db: Db, blobs: BlobStore, queue: TaskQueue | None, settings: Settings,
    presets: PresetResolver,
    uid: str, id: str, request_id: str | None = None,
) -> tuple[SessionState, str | None]:
    """Retry the failed submission, counting the retry only once the state changes."""
    s = data_docs.get_session(db, uid, id)
    if s.state == SESSION_DELETING:
        raise NotFoundError()
    cap = c.MAX_SESSION_RETRIES  # the same constant `retries_left` reads
    step = s.error.step if s.error else None
    if (
        step not in ("run", *RETRY_STATE)
        or not retry_allowed(s.model_dump(), cap, step)
        or has_final_report(db, uid, id, s.state)
    ):
        raise invalid_state()
    if step == "run":
        started = create_run(db, queue, settings, presets, uid, id, RunRequest(),
                             retry_max=cap, request_id=request_id)
        return "running", started.run_id
    to = RETRY_STATE[step]
    check_transition(s.state, to)
    if step == "validate" and not _upload_still_there(blobs, uid, id, s):
        raise invalid_state()
    if not pipeline_reservations.retry_step(db, uid, id, step, to, cap, STATE_PROGRESS[to]):
        raise invalid_state()  # lost a race: another retry won, or the session moved on
    # the stored count (this retry's own increment), not the pre-read: a stale read would repeat
    # an earlier task name and Cloud Tasks would drop the retry
    retries = max(s.retry_count + 1, data_docs.get_session(db, uid, id).retry_count)
    try:
        if queue is None:
            raise RuntimeError("no queue")
        queue.enqueue(TaskPayload(kind=step, uid=uid, sid=id, request_id=request_id, retry=retries))  # type: ignore[arg-type]
    except Exception as e:
        logs.failed("step_failed", session_id=id, step=step, error_code="upstream_unavailable",
                    exc_class=type(e).__name__, request_id=request_id)  # fmt: skip
        advance(
            db, uid, id, to=SESSION_FAILED, step=step,
            error=SessionError(
                code="upstream_unavailable", step=step, kind=kind_for_code("upstream_unavailable")
            ),
        )  # fmt: skip
        raise ApiError.of(503, "upstream_unavailable", "Could not start the retry.") from None
    return to, None  # type: ignore[return-value]


def _upload_still_there(blobs, uid: str, sid: str, s: SessionDoc) -> bool:
    """`validate` reads the staged copy (or an original an earlier attempt already moved); the
    bucket deletes staged objects after a day."""
    if any(blobs.exists(original_key(uid, sid, fmt)) for fmt in CANONICAL_TYPES):
        return True
    return s.upload is not None and blobs.exists(staging_key(uid, sid, s.upload.upload_id))


def start_with_repair(db: Db, uid: str, start: Callable[[], str]) -> str:
    """Run a start transaction; when it is refused for the concurrent-run cap, first reconcile
    the user's `active_runs` against the runs that really hold a slot (a leaked slot would
    otherwise 429 the user forever) and try once more if that freed any."""
    outcome = start()
    if outcome == "concurrent" and sessions_sweep.reconcile_active_runs(db, uid) > 0:
        outcome = start()
    return outcome
