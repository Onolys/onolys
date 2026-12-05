"""Start evaluations after input arrives, by hand, or by retrying a failed step."""

import logging
from collections.abc import Callable
from uuid import uuid4

from google.cloud.firestore_v1 import FieldFilter
from onolys_engine import CodedSpan

from onolys_api.external.cloud_tasks.queue import TaskPayload, TaskQueue
from onolys_api.external.firestore.store import Db, NotFoundError
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.pipeline import reservations as pipeline_reservations
from onolys_api.pipeline.engine import validate_coded_input
from onolys_api.pipeline.presets import PresetResolver, UnknownPreset
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import sweep as sessions_sweep
from onolys_api.sessions.models import SessionDoc, SessionError, retry_allowed
from onolys_api.sessions.state import (
    advance,
    check_transition,
    has_final_report,
    invalid_state,
    rating_final,
)
from onolys_api.tasks.errors import kind_for_code
from onolys_api.usage.charge import release_run_slot
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import constants as c
from onolys_api.utils import log
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    CANONICAL_TYPES,
    RUN_START_PROGRESS,
    SESSION_DELETING,
    SESSION_FAILED,
    SESSION_QUEUED,
    SESSION_RUNNING,
    STATE_PROGRESS,
    SessionState,
)
from onolys_api.utils.errors import ApiError
from onolys_api.utils.paths import original_key, staging_key


def maybe_start_first_run(
    db: Db, queue: TaskQueue, uid: str, sid: str, settings: Settings,
    request_id: str | None = None,
) -> None:  # fmt: skip
    """Start the automatic evaluation when inputs are ready, or park the session `queued` when a
    run slot is not free."""
    run_id = uuid4().hex
    outcome = start_with_repair(
        db, uid,
        lambda: pipeline_reservations.start_run(db,
            uid, sid, run_id, settings.max_active_runs, settings.git_sha, RUN_START_PROGRESS,
            pipeline_reservations.FIRST_RUN,
        ),
    )  # fmt: skip
    if outcome != "started":
        if outcome == "queued":
            log.emit("first_run_queued", session_id=sid, request_id=request_id)
        return
    if not _enqueue_run(db, queue, uid, sid, run_id, request_id):
        start_next_queued(db, queue, settings, uid)  # the slot freed again


def _enqueue_run(
    db: Db, queue: TaskQueue, uid: str, sid: str, run_id: str, request_id: str | None
) -> bool:
    """Enqueue the run task of a started run. On failure the run is compensated and the session
    fails through the normal writer (the SP04 refund applies); returns False then."""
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
        return False
    return True


def oldest_queued(db: Db, uid: str) -> str | None:
    """The id of the user's longest-waiting `queued` session (FIFO by `stage_started_at`)."""
    docs = list(
        db.client.collection(c.SESSIONS_COLLECTION)
        .where(filter=FieldFilter("uid", "==", uid))
        .where(filter=FieldFilter("state", "==", SESSION_QUEUED))
        .order_by("stage_started_at")
        .limit(1)
        .stream()
    )
    return docs[0].id if docs else None


def start_next_queued(
    db: Db, queue: TaskQueue, settings: Settings, uid: str, request_id: str | None = None
) -> None:
    """After a run slot is released: start the user's oldest queued sessions while slots are
    free. Each start is the one `start_run` transaction, so racing callers cannot double-start
    or exceed `max_active_runs`. Stops when the oldest cannot start (slot busy, or stuck). An
    enqueue failure fails that session (refund path) and the loop carries on. Never raises: the
    sweep is the backup."""
    try:
        while (sid := oldest_queued(db, uid)) is not None:
            run_id = uuid4().hex
            outcome = start_with_repair(
                db, uid,
                lambda sid=sid, run_id=run_id: pipeline_reservations.start_run(db,
                    uid, sid, run_id, settings.max_active_runs, settings.git_sha,
                    RUN_START_PROGRESS,
                    pipeline_reservations.StartPolicy(allowed_states=(SESSION_QUEUED,)),
                ),
            )  # fmt: skip
            if outcome == "started":
                _enqueue_run(db, queue, uid, sid, run_id, request_id)
            elif outcome != "not_ready" or oldest_queued(db, uid) == sid:
                return  # slot busy, or the oldest cannot start: leave it to the sweep
    except Exception as e:  # noqa: BLE001 - a failed hand-off must not fail the release
        log.emit("start_next_queued_failed", logging.WARNING, exc_class=type(e).__name__)


def create_run(
    db: Db, queue: TaskQueue, settings: Settings, presets: PresetResolver,
    uid: str, id: str, *, n_runs: int | None = None, preset: str | None = None,
    coded_span: CodedSpan | None = None, override_coded_span: bool = False,
    retry_max: int | None = None, run_id: str | None = None, request_id: str | None = None,
) -> str | None:  # fmt: skip
    """The one place runs are created: `POST /runs` (`retry_max=None`) or the run branch of
    `POST /sessions/{id}/retry` (`retry_max` = the cap). A retry re-runs the SAME submission (the
    failed run's preset, n_runs and span) as a new run id; the db transaction counts the retry
    only when the run starts, and re-charges the month when a refund released the unit.
    A supplied span replaces the saved span only when override_coded_span is set, including
    when the caller explicitly cleared the span. If no run id is given, generate a new one.
    """
    s = sessions_docs.get_session(db, uid, id)
    if s.state == SESSION_DELETING:
        raise NotFoundError()
    retry = retry_max is not None
    if has_final_report(db, uid, id, s.state):
        raise rating_final()
    allowed = (SESSION_FAILED,) if retry else c.MANUAL_RUN_STATES
    if s.state not in allowed or not (
        s.transcript_ready and s.speaker_confirmed and s.clinician_speaker
    ):
        raise invalid_state()
    requested_preset = preset
    preset = s.preset
    span = s.coded_span
    if retry:
        prior = run_docs.list_runs(db, uid, id)
        if prior:
            preset, n_runs = prior[-1].preset, prior[-1].n_runs
            span = prior[-1].coded_span
    elif requested_preset is not None:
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
    # One transaction: state check, slot reservation, run creation, first_run_id and `running`.
    # The loser of a race gets 409 and holds no slot.
    outcome = start_with_repair(
        db, uid,
        lambda: pipeline_reservations.start_run(db,
            uid, id, run_id, settings.max_active_runs, settings.git_sha, RUN_START_PROGRESS,
            pipeline_reservations.StartPolicy(
                allowed_states=allowed, n_runs=n_runs, preset=preset,
                coded_span=span.model_dump(exclude_none=True) if span else None,
                retry_max=retry_max,
                charge=LimitDefaults.from_settings(settings),
            ),
        ),
    )  # fmt: skip
    if outcome == "not_ready":
        raise invalid_state()
    if outcome == "concurrent":
        raise ApiError.of(429, "concurrent_runs", c.CONCURRENT_MESSAGE)
    if outcome == "queued":  # a busy retry waits; it is already paid and counted
        return None
    if not _enqueue_run(db, queue, uid, id, run_id, request_id):
        start_next_queued(db, queue, settings, uid)
        raise ApiError.of(503, c.ERROR_UPSTREAM_UNAVAILABLE, "Could not start the run.") from None
    return run_id


def _compensate(db, uid: str, sid: str, run_id: str) -> None:
    """The run never started: mark it failed and give its `active_runs` slot back. The upload
    unit is refunded by the failure hook of the `advance(FAILED)` that follows."""
    try:
        run_docs.update_run(
            db, uid, sid, run_id, {"status": c.TASK_FAILED, "error": c.ERROR_UPSTREAM_UNAVAILABLE}
        )
    except NotFoundError:
        pass
    try:
        release_run_slot(db, uid, sid, run_id)
    except NotFoundError:
        pass


def retry_session(
    db: Db, blobs: BlobStore, queue: TaskQueue, settings: Settings,
    presets: PresetResolver,
    uid: str, id: str, request_id: str | None = None,
) -> tuple[SessionState, str | None]:
    """Retry the failed submission, counting the retry only once the state changes."""
    s = sessions_docs.get_session(db, uid, id)
    if s.state == SESSION_DELETING:
        raise NotFoundError()
    cap = c.MAX_SESSION_RETRIES  # the same constant `retries_left` reads
    step = s.error.step if s.error else None
    if (
        step not in (c.TASK_RUN, *c.RETRY_STEP_STATES)
        or not retry_allowed(s.model_dump(), cap, step)
        or has_final_report(db, uid, id, s.state)
    ):
        raise invalid_state()
    if step == c.TASK_RUN:
        run_id = create_run(db, queue, settings, presets, uid, id,
                            retry_max=cap, request_id=request_id)
        return (SESSION_RUNNING if run_id else SESSION_QUEUED), run_id
    to = c.RETRY_STEP_STATES[step]
    check_transition(s.state, to)
    if step == c.TASK_VALIDATE and not _upload_still_there(blobs, uid, id, s):
        raise invalid_state()
    if not pipeline_reservations.retry_step(
        db, uid, id, step, to, cap, STATE_PROGRESS[to], LimitDefaults.from_settings(settings)
    ):
        raise invalid_state()  # lost a race: another retry won, or the session moved on
    # the stored count (this retry's own increment), not the pre-read: a stale read would repeat
    # an earlier task name and Cloud Tasks would drop the retry
    retries = max(s.retry_count + 1, sessions_docs.get_session(db, uid, id).retry_count)
    try:
        queue.enqueue(TaskPayload(kind=step, uid=uid, sid=id, request_id=request_id, retry=retries))  # type: ignore[arg-type]
    except Exception as e:
        log.failed(
            "step_failed", session_id=id, step=step, error_code=c.ERROR_UPSTREAM_UNAVAILABLE,
            exc_class=type(e).__name__, request_id=request_id,
        )
        advance(
            db, uid, id, to=SESSION_FAILED, step=step,
            error=SessionError(
                code=c.ERROR_UPSTREAM_UNAVAILABLE, step=step,
                kind=kind_for_code(c.ERROR_UPSTREAM_UNAVAILABLE),
            ),
        )  # fmt: skip
        raise ApiError.of(503, c.ERROR_UPSTREAM_UNAVAILABLE, "Could not start the retry.") from None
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
    if outcome in ("concurrent", "queued") and sessions_sweep.reconcile_active_runs(db, uid) > 0:
        outcome = start()
    return outcome
