"""Start evaluations after input arrives or by hand."""

from uuid import uuid4

from onolys_engine import CodedSpan

from onolys_api.external.cloud_tasks.queue import TaskPayload, TaskQueue
from onolys_api.external.firestore.store import Db, NotFoundError
from onolys_api.pipeline import reservations as pipeline_reservations
from onolys_api.pipeline.engine import validate_coded_input
from onolys_api.pipeline.presets import PresetResolver, UnknownPreset
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionError
from onolys_api.sessions.state import (
    advance,
    has_final_report,
    invalid_state,
    rating_final,
)
from onolys_api.tasks.errors import kind_for_code
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import constants as c
from onolys_api.utils import log
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    RUN_START_PROGRESS,
    SESSION_DELETING,
    SESSION_FAILED,
)
from onolys_api.utils.errors import ApiError


def maybe_start_first_run(
    db: Db, queue: TaskQueue, uid: str, sid: str, settings: Settings,
    request_id: str | None = None,
) -> None:  # fmt: skip
    """Queue the automatic evaluation when inputs are ready and quota permits it."""
    run_id = uuid4().hex
    outcome = pipeline_reservations.start_run(
        db, uid, sid, run_id, settings.git_sha, RUN_START_PROGRESS,
        pipeline_reservations.FIRST_RUN,
    )
    if outcome != "started":
        return
    try:
        queue.enqueue(
            TaskPayload(kind=c.TASK_RUN, uid=uid, sid=sid, run_id=run_id, request_id=request_id)
        )
    except Exception as e:
        log.failed(
            "run_failed", session_id=sid, run_id=run_id, step=c.TASK_RUN,
            error_code=c.ERROR_UPSTREAM_UNAVAILABLE, exc_class=type(e).__name__,
            request_id=request_id,
        )  # fmt: skip
        _compensate(db, uid, sid, run_id)
        advance(  # the failure hook refunds the session's charge in this transaction
            db, uid, sid, to=SESSION_FAILED, step=None,
            error=SessionError(
                code=c.ERROR_UPSTREAM_UNAVAILABLE, step=c.TASK_RUN,
                kind=kind_for_code(c.ERROR_UPSTREAM_UNAVAILABLE),
            ),
        )  # fmt: skip


def create_run(
    db: Db, queue: TaskQueue, settings: Settings, presets: PresetResolver,
    uid: str, id: str, *, n_runs: int | None = None, preset: str | None = None,
    coded_span: CodedSpan | None = None, override_coded_span: bool = False,
    run_id: str | None = None, request_id: str | None = None,
) -> str:  # fmt: skip
    """The one place runs are created: `POST /runs`.
    A supplied span replaces the saved span only when override_coded_span is set, including
    when the caller explicitly cleared the span. If no run id is given, generate a new one.
    """
    s = sessions_docs.get_session(db, uid, id)
    if s.state == SESSION_DELETING:
        raise NotFoundError()
    if has_final_report(db, uid, id, s.state):
        raise rating_final()
    allowed = c.MANUAL_RUN_STATES
    if s.state not in allowed or not (
        s.transcript_ready and s.speaker_confirmed and s.clinician_speaker
    ):
        raise invalid_state()
    requested_preset = preset
    preset = s.preset
    span = s.coded_span
    if requested_preset is not None:
        try:
            preset, _ = presets.resolve(requested_preset, s.language)
        except UnknownPreset as e:
            raise ApiError.of(422, "invalid_parameters", f"preset: {e}") from None
    if override_coded_span:
        span = coded_span
    transcript = sessions_docs.get_transcript(db, uid, id, c.TRANSCRIPT_ID).transcript
    if transcript is None:
        raise invalid_state()
    validate_coded_input(transcript, span)
    run_id = run_id or uuid4().hex
    # One transaction: state check, run creation, first_run_id and `running`.
    # The loser of a race gets 409.
    outcome = pipeline_reservations.start_run(
        db, uid, id, run_id, settings.git_sha, RUN_START_PROGRESS,
        pipeline_reservations.StartPolicy(
            allowed_states=allowed, n_runs=n_runs, preset=preset,
            coded_span=span.model_dump(exclude_none=True) if span else None,
            charge=LimitDefaults.from_settings(settings),
        ),
    )
    if outcome == "not_ready":
        raise invalid_state()
    try:
        queue.enqueue(
            TaskPayload(
                kind=c.TASK_RUN, uid=uid, sid=id, run_id=run_id,
                request_id=request_id,
            )
        )  # fmt: skip
    except Exception as e:
        log.failed(
            "run_failed", session_id=id, run_id=run_id, step=c.TASK_RUN,
            error_code=c.ERROR_UPSTREAM_UNAVAILABLE, exc_class=type(e).__name__,
            request_id=request_id,
        )  # fmt: skip
        _compensate(db, uid, id, run_id)
        advance(
            db, uid, id, to=SESSION_FAILED, step=None,
            error=SessionError(
                code=c.ERROR_UPSTREAM_UNAVAILABLE, step=c.TASK_RUN,
                kind=kind_for_code(c.ERROR_UPSTREAM_UNAVAILABLE),
            ),
        )  # fmt: skip
        raise ApiError.of(503, c.ERROR_UPSTREAM_UNAVAILABLE, "Could not start the run.") from None
    return run_id


def _compensate(db, uid: str, sid: str, run_id: str) -> None:
    """The run never started: mark it failed. The upload unit is refunded by the failure hook
    of the `advance(FAILED)` that follows."""
    try:
        run_docs.update_run(
            db, uid, sid, run_id, {"status": c.TASK_FAILED, "error": c.ERROR_UPSTREAM_UNAVAILABLE}
        )
    except NotFoundError:
        pass
