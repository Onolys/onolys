"""`/v1/sessions`: create (idempotent), list, get. Mutations return 202 with ids."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field

from onolys_api import constants, logs
from onolys_api.adapters.error_map import kind_for_code
from onolys_api.audio.rules import CANONICAL_TYPES
from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.client_info import client_info
from onolys_api.constants import MAX_KEY_LEN, STATE_PROGRESS
from onolys_api.data.models import (
    FailureKind,
    SessionCancel,
    SessionDoc,
    SessionError,
    SessionState,
    retry_allowed,
)
from onolys_api.data.paths import original_key, staging_key
from onolys_api.errors import ApiError, ErrorResponse
from onolys_api.jobs.queue import TaskPayload
from onolys_api.repo.base import NotFoundError
from onolys_api.routes.ids import ResourceId
from onolys_api.routes.runs import RunRequest, begin_run
from onolys_api.sessions import creation as session_creation
from onolys_api.sessions import lifecycle as session_lifecycle
from onolys_api.sessions.creation import CreateSessionRequest, CreateSessionResponse, SessionRef
from onolys_api.sessions.deletion import request_delete
from onolys_api.sessions.state import (
    advance,
    check_transition,
    has_final_report,
    invalid_state,
)

ERRORS = {"default": {"model": ErrorResponse, "description": "Error"}}
router = APIRouter(prefix="/sessions", tags=["sessions"], responses=ERRORS)
User = Annotated[AuthUser, Depends(current_user)]


class SessionListItem(BaseModel):
    id: str
    title: str | None = None
    status: SessionState
    created_at: datetime
    latest_report_version: int | None = None
    error_code: str | None = None
    interview_id: str | None = Field(None, description="Set for sessions made from an AI interview")
    counted: bool | None = Field(
        None, description="Did the session end (cancelled or failed) having used a unit; null n/a"
    )


class SessionList(BaseModel):
    items: list[SessionListItem]
    next_cursor: str | None = None


class Flags(BaseModel):
    transcript_ready: bool
    speaker_confirmed: bool
    rating_submitted: bool
    has_rating: bool


class SessionErrorInfo(BaseModel):
    code: str


class SessionDetail(BaseModel):
    id: str
    title: str | None = None
    status: SessionState
    step: str | None = None
    progress: int
    flags: Flags
    warnings: list[str]
    error: SessionErrorInfo | None = None
    error_kind: FailureKind | None = Field(
        None, description="Failure kind: transient, permanent_internal or user_file; null if ok"
    )
    retries_left: int | None = Field(
        None, description="Retries left after a transient failure (0 otherwise); null if ok"
    )
    latest_report_version: int | None = None
    language: str
    n_runs: int
    preset: str | None = None
    interview_id: str | None = Field(
        default=None,
        description="Set when an AI interview created this session: its first run is free.",
    )
    cancel: SessionCancel | None = Field(
        None, description="Set once cancelled: whether it used a unit, how many, and when"
    )
    counted: bool | None = Field(
        None, description="Did the session end (cancelled or failed) having used a unit; null n/a"
    )
    started_at: datetime | None = Field(
        None, description="First entry to uploading (a re-run: its start); null before"
    )
    stage_started_at: datetime | None = Field(None, description="Entered the current state")
    waited_ms: int = Field(0, description="Total milliseconds spent waiting for the user input")
    audio_s: float | None = Field(None, description="Recording duration in seconds")
    progress_next: int | None = Field(
        None, description="Base percent of the next stage (99 on the last); null when none"
    )
    stage_expected_s: int | None = Field(
        None, description="Typical seconds the current stage takes; null when untimed"
    )
    free_run: bool = Field(
        default=False,
        description=(
            "True for an interview session whose free run stands: its run, and Try again after a "
            "failed free run, cost nothing against the daily evaluation cap."
        ),
    )
    created_at: datetime
    updated_at: datetime
    links: dict[str, str]


def _counted(s: SessionDoc) -> bool | None:
    if s.cancel is not None:
        return s.cancel.counted
    return s.error.counted if s.error else None


@router.post(
    "",
    operation_id="createSession",
    status_code=202,
    response_model=CreateSessionResponse,
    summary="Create a session",
    description=(
        "Writes the session and its PHI-free `session_status` document before returning. "
        "`Idempotency-Key` replays the original response for 24 h; the same key with a different "
        "body is 409 `conflict`. With `interview_id` the interview must be the caller's (404 "
        "otherwise), `ended` (else 409 `invalid_state`) and not linked to a session yet (else 409 "
        "`conflict`, except that a repeat while its session is still `created|uploading` returns "
        "that session, so a lost response can be retried); the link and the session are written "
        "atomically, `language` comes from the scenario and `ratings/draft` is prefilled with its "
        "`change_goal`."
    ),
)
def create_session(
    request: Request,
    response: Response,
    body: CreateSessionRequest,
    user: User,
    idempotency_key: Annotated[
        str | None,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=MAX_KEY_LEN,
            description="Client-chosen key; replays for 24 h",
        ),
    ] = None,
) -> CreateSessionResponse:
    result, replayed = session_creation.create_session(
        request.app.state.repo, request.app.state.presets, request.app.state.scenarios,
        user.uid, body, client_info(request, body.client), datetime.now(UTC), idempotency_key,
    )
    if replayed:
        response.headers["Idempotent-Replayed"] = "true"
    return result


@router.get(
    "",
    operation_id="listSessions",
    response_model=SessionList,
    summary="The caller's sessions, newest first (in-flight and failed included)",
    description=(
        "Not strictly read-only: a session whose pipeline has stalled past its deadline is marked "
        "`failed` here (lazily, in a transaction that yields to a finished task), so no sweeper "
        "job is needed. Sessions being deleted are skipped without shortening the page. "
        "`next_cursor` is an opaque position and stays valid if its session is deleted."
    ),
)
def list_sessions(
    request: Request,
    user: User,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
) -> SessionList:
    page = session_lifecycle.list_sessions(
        request.app.state.repo, user.uid, request.app.state.settings,
        request.app.state.clock, limit, cursor,
    )
    items = [
        SessionListItem(
            id=s.id,
            title=s.title,
            status=s.state,
            created_at=s.created_at,
            latest_report_version=s.latest_report_version,
            error_code=s.error.code if s.error else None,
            interview_id=s.interview_id,
            counted=_counted(s),
        )
        for s in page.items
    ]
    return SessionList(items=items, next_cursor=page.next_cursor)


@router.get(
    "/{id}",
    operation_id="getSession",
    response_model=SessionDetail,
    summary="Session status snapshot (the web app uses the session_status listener instead)",
    description=(
        "Not strictly read-only: a stalled session is marked `failed` on read (see "
        "`listSessions`)."
    ),
)
def get_session(id: ResourceId, request: Request, user: User) -> SessionDetail:
    s, st = session_lifecycle.get_session(
        request.app.state.repo, user.uid, id, request.app.state.settings, request.app.state.clock,
    )
    base = f"/v1/sessions/{id}"
    links = {"self": base}
    if s.transcript_ready:
        links["transcript"] = f"{base}/transcript"
    if s.latest_report_version:
        links["reports"] = f"{base}/reports"
    return SessionDetail(
        id=id,
        title=s.title,
        status=s.state,
        step=st.step,
        progress=st.progress,
        flags=Flags(
            transcript_ready=s.transcript_ready,
            speaker_confirmed=s.speaker_confirmed,
            rating_submitted=s.rating_submitted,
            has_rating=s.has_rating,
        ),
        warnings=s.warnings,
        error={"code": s.error.code} if s.error else None,
        error_kind=st.error_kind if s.error else None,
        retries_left=st.retries_left if s.error else None,
        latest_report_version=s.latest_report_version,
        language=s.language,
        n_runs=s.n_runs,
        preset=s.preset,
        interview_id=s.interview_id,
        free_run=bool(s.interview_id),
        cancel=s.cancel,
        counted=st.counted if st.counted is not None else _counted(s),
        started_at=st.started_at,
        stage_started_at=st.stage_started_at,
        waited_ms=st.waited_ms,
        audio_s=st.audio_s,
        progress_next=st.progress_next,
        stage_expected_s=st.stage_expected_s,
        created_at=s.created_at,
        updated_at=s.updated_at,
        links=links,
    )


class RetryStarted(BaseModel):
    session: SessionRef
    run_id: str | None = Field(None, description="The new run, when the failed step was `run`")


# the step that failed -> the state it re-enters (`run` goes through `begin_run`)
RETRY_STATE = {"validate": "validating", "transcribe": "transcribing"}


@router.post(
    "/{id}/retry",
    operation_id="retrySession",
    status_code=202,
    response_model=RetryStarted,
    summary="Retry the step that failed (capped, one path for every step)",
    description=(
        "Allowed only for a `failed` session whose error kind is `transient`, with retries "
        "left (`MAX_SESSION_RETRIES`, 3) and no final rating; otherwise 409 `invalid_state`. "
        "One transaction counts the retry and moves the state: `validate` re-enters "
        "`validating` (409 if the staged upload is gone), `transcribe` re-enters "
        "`transcribing` with a fresh step record, `run` starts a new run with the failed run's "
        "preset, n_runs and span, reserving a unit like a fresh start (429 `daily_cap_reached` "
        "or `concurrent_runs`; a refused retry is not counted)."
    ),
)
def retry_session(id: ResourceId, request: Request, user: User) -> RetryStarted:
    repo, blobs, uid = request.app.state.repo, request.app.state.blobs, user.uid
    rid = getattr(request.state, "request_id", None)
    s = repo.get_session(uid, id)
    if s.state == "deleting":
        raise NotFoundError()
    cap = constants.MAX_SESSION_RETRIES  # the same constant `retries_left` reads
    step = s.error.step if s.error else None
    if (
        step not in ("run", *RETRY_STATE)
        or not retry_allowed(s.model_dump(), cap, step)
        or has_final_report(repo, uid, id, s.state)
    ):
        raise invalid_state()
    if step == "run":
        started = begin_run(request, user, id, RunRequest(), retry_max=cap)
        return RetryStarted(session=SessionRef(id=id, status="running"), run_id=started.run_id)
    to = RETRY_STATE[step]
    check_transition(s.state, to)
    if step == "validate" and not _upload_still_there(blobs, uid, id, s):
        raise invalid_state()
    if not repo.retry_step(uid, id, step, to, cap, STATE_PROGRESS[to]):
        raise invalid_state()  # lost a race: another retry won, or the session moved on
    # the stored count (this retry's own increment), not the pre-read: a stale read would repeat
    # an earlier task name and Cloud Tasks would drop the retry
    retries = max(s.retry_count + 1, repo.get_session(uid, id).retry_count)
    try:
        queue = getattr(request.app.state, "queue", None)
        if queue is None:
            raise RuntimeError("no queue")
        queue.enqueue(TaskPayload(kind=step, uid=uid, sid=id, request_id=rid, retry=retries))  # type: ignore[arg-type]
    except Exception as e:
        logs.failed("step_failed", session_id=id, step=step, error_code="upstream_unavailable",
                    exc_class=type(e).__name__, request_id=rid)  # fmt: skip
        advance(
            repo, uid, id, to="failed", step=step,
            error=SessionError(
                code="upstream_unavailable", step=step, kind=kind_for_code("upstream_unavailable")
            ),
        )  # fmt: skip
        raise ApiError.of(503, "upstream_unavailable", "Could not start the retry.") from None
    return RetryStarted(session=SessionRef(id=id, status=to))  # type: ignore[arg-type]


def _upload_still_there(blobs, uid: str, sid: str, s: SessionDoc) -> bool:
    """`validate` reads the staged copy (or an original an earlier attempt already moved); the
    bucket deletes staged objects after a day."""
    if any(blobs.exists(original_key(uid, sid, fmt)) for fmt in CANONICAL_TYPES):
        return True
    return s.upload is not None and blobs.exists(staging_key(uid, sid, s.upload.upload_id))


class CancelResult(BaseModel):
    counted: bool = Field(description="Did the cancel use a unit of the daily limit")


@router.post(
    "/{id}/cancel",
    operation_id="cancelSession",
    response_model=CancelResult,
    summary="Cancel a session that is still being processed",
    description=(
        "Moves a session in any in-progress state (`created` ... `running`) to the terminal "
        "`cancelled` state in one transaction; workers stop at their next check and nothing is "
        "deleted. `counted` says whether a unit was used: transcription had started and no run "
        "was reserved (interview sessions never count). Repeating it answers 200 with the same "
        "`counted` and charges nothing more. Never 429, even over the cap. `report_ready` and "
        "`failed` are 409 `invalid_state`; `deleting`, unknown or another user's is 404."
    ),
)
def cancel_session(id: ResourceId, request: Request, user: User) -> CancelResult:
    counted = session_lifecycle.request_cancel(
        request.app.state.repo, user.uid, id, request.app.state.settings, request.app.state.clock,
    )
    return CancelResult(counted=counted)


@router.delete(
    "/{id}",
    operation_id="deleteSession",
    status_code=204,
    response_class=Response,
    summary="Hard delete: audio, transcript, ratings, runs, reports, status",
    description=(
        "Marks the session `deleting`, removes every stored object and document, then answers "
        "204. If storage or Firestore fails the session stays `deleting` (hidden everywhere), a "
        "cleanup task finishes it, and this call answers 503 `upstream_unavailable`: repeat it "
        "or wait. Deleting a finished session again answers 404. Usage counters are kept."
    ),
)
def delete_session(id: ResourceId, request: Request, user: User) -> Response:
    request_delete(
        request.app.state.repo, request.app.state.blobs, user.uid, id,
        getattr(request.app.state, "queue", None), request.app.state.clock,
        getattr(request.state, "request_id", None),
    )
    return Response(status_code=204)
