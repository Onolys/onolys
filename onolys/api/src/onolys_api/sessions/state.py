"""Session state changes and processing progress.

`advance` is the single status-mirror helper: every state/step/progress/flag/error change goes
through it, and it writes `sessions/{sid}` and `session_status/{sid}` in ONE db transaction
(`lifecycle.transition_session`): the read, the allowed-source check and the write are atomic, so a
concurrent cancel/delete mark cannot be overwritten. The status document carries no text.

The first-run gate, queued starts and retries use pipeline reservation transactions because they
also reserve usage.
"""

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import Db, NotFoundError
from onolys_api.reports import docs as report_docs
from onolys_api.sessions.models import (
    SessionDoc,
    SessionError,
    SessionStatusDoc,
    error_status_fields,
)
from onolys_api.utils import constants as c
from onolys_api.utils.constants import (
    FLAGS,
    MAX_PROGRESS,
    NEXT_STATE,
    RUN_START_PROGRESS,
    STAGE_EXPECTED_S,
    STAGE_WEIGHTS,
    STAGES,
    STATE_PROGRESS,
    TRANSCRIBE_BASE_S,
    TRANSCRIBE_MAX_S,
    TRANSCRIBE_MIN_S,
    TRANSCRIBE_PER_AUDIO_S,
    TRANSITIONS,
)
from onolys_api.utils.errors import ApiError

_KEEP: Any = object()


def invalid_state() -> ApiError:
    """Build the shared 409 when the current processing state prevents an operation."""
    return ApiError.of(409, "invalid_state", "The session is not in a state that allows this.")


def rating_final() -> ApiError:
    """Build the 409 for edits or new coding runs after the rating is locked."""
    return ApiError.of(
        409, "rating_final", "The rating is final once submitted and cannot be changed or re-run."
    )


def has_final_report(db, uid: str, sid: str, state: str) -> bool:
    """A successful report (or a version from earlier data) makes the rating final."""
    return state == c.SESSION_REPORT_READY or bool(report_docs.list_reports(db, uid, sid))


def check_transition(current: str, to: str) -> None:
    """Reject any destination outside the current state's allowed moves."""
    if to not in TRANSITIONS.get(current, frozenset()):
        raise invalid_state()


def next_progress(current: int, to: str) -> int:
    """Progress after entering `to`. Never decreases, except a re-run restarting at 45 (see
    `advance`); `failed`/`deleting` keep the last value."""
    return max(current, STATE_PROGRESS.get(to, current))


def stage_progress(current: int, stage: str) -> int:
    """Add a finished stage's weight. Capped at 99: 100 belongs to `report_ready`."""
    if stage not in STAGE_WEIGHTS:
        raise ValueError(f"unknown stage {stage!r}")
    return min(MAX_PROGRESS, current + STAGE_WEIGHTS[stage])


Plan = Callable[[SessionDoc, SessionStatusDoc], "tuple[dict[str, Any], dict[str, Any]] | None"]


def transition_plan(
    *,
    to: str | None = None,
    step: Any = _KEEP,
    error: SessionError | None | Any = _KEEP,
    flags: dict[str, bool] | None = None,
    stage_done: str | None = None,
    latest_report_version: int | None | Any = _KEEP,
    only_from: tuple[str, ...] | None = None,
    extra_fields: dict[str, Any] | None = None,
    guard: Callable[[SessionDoc], None] | None = None,
) -> Plan:
    """Build the pure plan run inside the lifecycle transaction.

    It gets the freshly read session and status and returns the field updates (or None for
    "nothing to write"). It raises for a refused move (409 invalid_state), so the check and the
    write see the same state. `only_from`: the session must be in one of these states.
    `extra_fields`: more session-only fields. `guard`: an extra check on the session.
    A change without `to` on a `deleting` session is a 404, on a `cancelled` one a 409."""
    if to == c.SESSION_FAILED and (error is _KEEP or error is None):
        raise ValueError("a failed session needs an error")
    if flags and not set(flags) <= set(FLAGS):
        raise ValueError("unknown flag")

    def plan(session: SessionDoc, status: SessionStatusDoc):
        if to is None:
            if session.state == c.SESSION_DELETING:
                raise NotFoundError()
            if session.state == c.SESSION_CANCELLED:
                raise invalid_state()
        elif to == c.SESSION_DELETING and session.state == c.SESSION_DELETING:
            return None  # a second Delete (or the cleanup task) finds it already marked
        else:
            check_transition(session.state, to)
        if only_from is not None and session.state not in only_from:
            raise invalid_state()
        if guard is not None:
            guard(session)
        return _build_fields(
            session, status, to, step, error, flags, stage_done, latest_report_version,
            extra_fields,
        )  # fmt: skip

    return plan


def _build_fields(
    session, status, to, step, error, flags, stage_done, latest_report_version, extra_fields
):
    """Compute private and client-visible updates together, including stage timing and progress."""
    new_state = to or session.state
    progress = status.progress
    if to == c.SESSION_RUNNING and session.state in (c.SESSION_REPORT_READY, c.SESSION_FAILED):
        progress = RUN_START_PROGRESS  # a re-run restarts
    elif to is not None:
        progress = next_progress(progress, to)
    if stage_done is not None:
        progress = stage_progress(progress, stage_done)

    if error is _KEEP and to is not None and to != c.SESSION_FAILED:
        error = None
    s_fields: dict[str, Any] = {"state": new_state}
    st_fields: dict[str, Any] = {"state": new_state, "progress": progress}
    new_step = session.step if step is _KEEP else step
    if to is not None:
        now = utcnow()
        s_fields["stage_started_at"] = now  # the stale check keys off this, not updated_at
        st_fields.update(
            entry_fields(session.state, session.stage_started_at, status.model_dump(), to,
                         new_step, now)
        )  # fmt: skip
    elif step is not _KEEP or stage_done is not None:
        st_fields.update(stage_fields(new_state, new_step, status.audio_s))
    if stage_done is not None and new_state == c.SESSION_RUNNING:
        after = STAGES[STAGES.index(stage_done) + 1 :][:1]
        st_fields.update(stage_fields(c.SESSION_RUNNING, after[0] if after else STAGES[-1], None))
    if step is not _KEEP:
        s_fields["step"] = step
        st_fields["step"] = step
    if error is not _KEEP:
        s_fields["error"] = error.model_dump() if error else None
        st_fields.update(error_status_fields(error, session.retry_count))
    if latest_report_version is not _KEEP:
        s_fields["latest_report_version"] = latest_report_version
        st_fields["latest_report_version"] = latest_report_version
    for k, v in (flags or {}).items():
        s_fields[k] = v
        st_fields[k] = v
    s_fields.update(extra_fields or {})
    return s_fields, st_fields


def advance(
    db: Db,
    uid: str,
    sid: str,
    *,
    to: str | None = None,
    step: Any = _KEEP,
    error: SessionError | None | Any = _KEEP,
    flags: dict[str, bool] | None = None,
    stage_done: str | None = None,
    latest_report_version: int | None | Any = _KEEP,
    only_from: tuple[str, ...] | None = None,
    extra_fields: dict[str, Any] | None = None,
) -> None:
    """Apply one change to the session and mirror it to `session_status` in ONE db transaction
    (`transition_session`): the state check and the write see the same state, so a concurrent
    cancel/delete mark is never overwritten.

    `to`: validated against TRANSITIONS (409 invalid_state). `step`: the stage label.
    `error`: the error (session.error + status.error_code); entering a non-failed state clears
    it unless given; `failed` requires one. `stage_done`: a stage finished or failed, adds its
    weight. `only_from`: the session must be in one of these states (else 409 invalid_state).
    `extra_fields`: more session-only fields, written in the same transaction.
    Raises NotFoundError for another user's session.
    """
    from onolys_api.sessions import lifecycle

    lifecycle.transition_session(db,
        uid, sid,
        transition_plan(
            to=to, step=step, error=error, flags=flags, stage_done=stage_done,
            latest_report_version=latest_report_version, only_from=only_from,
            extra_fields=extra_fields,
        ),
    )  # fmt: skip


def stage_expected_s(state: str, step: str | None, audio_s: float | None) -> int | None:
    """Typical duration (s) of the current stage; None for a state with no timed stage.
    Transcription: `clamp(20 + 0.2 x audio_s, 30, 600)`; an unknown `audio_s` counts as 0."""
    if state == c.SESSION_TRANSCRIBING:
        raw = TRANSCRIBE_BASE_S + TRANSCRIBE_PER_AUDIO_S * max(0.0, audio_s or 0.0)
        return round(min(TRANSCRIBE_MAX_S, max(TRANSCRIBE_MIN_S, raw)))
    if state == c.SESSION_RUNNING:
        return STAGE_EXPECTED_S[step if step in STAGE_WEIGHTS else STAGES[0]]
    return STAGE_EXPECTED_S.get(state)


def progress_next(state: str, step: str | None) -> int | None:
    """Base % of the stage after the current one; the last stage (and `running` as a whole)
    caps at 99. None for a state with no next stage (done, failed, cancelled, deleting)."""
    if state == c.SESSION_RUNNING:
        stage = step if step in STAGE_WEIGHTS else STAGES[0]
        if stage == STAGES[-1]:
            return MAX_PROGRESS  # 100 is `report_ready`
        done = STAGES[: STAGES.index(stage) + 1]
        return RUN_START_PROGRESS + sum(STAGE_WEIGHTS[s] for s in done)
    nxt = NEXT_STATE.get(state)
    return STATE_PROGRESS[nxt] if nxt else None


def stage_fields(state: str, step: str | None, audio_s: float | None) -> dict[str, Any]:
    """Supply the next progress target and expected duration for the client display."""
    return {
        "progress_next": progress_next(state, step),
        "stage_expected_s": stage_expected_s(state, step, audio_s),
    }


def _ms_between(start: datetime | None, end: datetime) -> int:
    """Measure elapsed time in rounded milliseconds, treating absent starts as zero."""
    return max(0, round((end - start).total_seconds() * 1000)) if start else 0


def timing_fields(
    prev_state: str,
    prev_entered: datetime | None,
    status: Mapping[str, Any],
    to: str,
    now: datetime,
) -> dict[str, Any]:
    """`stage_started_at`, plus `started_at` (first `uploading`, or a transcript upload leaving
    `created`; a re-run from `report_ready` restarts it and `waited_ms`) and `waited_ms` (grows
    when `awaiting_input` or `queued` is left)."""
    out: dict[str, Any] = {"stage_started_at": now}
    waited = status.get("waited_ms") or 0
    if prev_state in (c.SESSION_AWAITING_INPUT, c.SESSION_QUEUED):
        waited += _ms_between(prev_entered, now)
    # first processing: audio enters `uploading`; a transcript goes `created` -> `awaiting_input`
    first = to == c.SESSION_UPLOADING or (
        prev_state == c.SESSION_CREATED and to == c.SESSION_AWAITING_INPUT
    )
    if first and not status.get("started_at"):
        out["started_at"] = now
    if to == c.SESSION_RUNNING and prev_state == c.SESSION_REPORT_READY:
        out["started_at"], waited = now, 0
    out["waited_ms"] = waited
    return out


def entry_fields(
    prev_state: str,
    prev_entered: datetime | None,
    status: Mapping[str, Any],
    to: str,
    step: str | None,
    now: datetime,
) -> dict[str, Any]:
    """Every progress field written when a session enters `to` (status doc only)."""
    return {
        **timing_fields(prev_state, prev_entered, status, to, now),
        **stage_fields(to, step, status.get("audio_s")),
    }
