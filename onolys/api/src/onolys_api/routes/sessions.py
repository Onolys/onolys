"""`/v1/sessions`: create (idempotent), list, get. Mutations return 202 with ids."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from onolys_engine import CodedSpan
from pydantic import BaseModel, ConfigDict, Field, field_validator

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.pipeline import start as pipeline_start
from onolys_api.sessions import creation as session_creation
from onolys_api.sessions import lifecycle as session_lifecycle
from onolys_api.sessions.creation import CreateSessionResponse, SessionRef
from onolys_api.sessions.deletion import request_delete
from onolys_api.sessions.models import SessionCancel, SessionDoc
from onolys_api.utils.constants import (
    MAX_KEY_LEN,
    SESSION_TITLE_MAX_CHARS,
    FailureKind,
    SessionState,
)
from onolys_api.utils.errors import ERROR_RESPONSES
from onolys_api.utils.http import ClientInfo, client_info
from onolys_api.utils.ids import ResourceId
from onolys_api.utils.transcript_input import is_supported_language

router = APIRouter(prefix="/sessions", tags=["sessions"], responses=ERROR_RESPONSES)
User = Annotated[AuthUser, Depends(current_user)]


class CreateSessionRequest(BaseModel):
    """Settings for a new session built from a recording, transcript or practice interview."""
    model_config = ConfigDict(extra="forbid")

    coded_span: CodedSpan | None = Field(
        None, description="Half-open milliseconds or zero-based turn range; null codes all turns."
    )
    language: str = Field("auto", description="BCP-47 tag or `auto`")
    n_runs: int = Field(1, ge=1, le=5)
    preset: str | None = Field(None, max_length=64, description="Allowlisted preset name")
    title: str | None = Field(None, max_length=SESSION_TITLE_MAX_CHARS)
    interview_id: str | None = Field(
        None,
        min_length=1,
        max_length=100,
        description=(
            "An `ended`, not yet linked AI interview of the caller: the session takes its "
            "scenario language and title (unless `title` is set) and a prefilled rating draft"
        ),
    )

    client: ClientInfo | None = Field(
        None, description="Optional: which web build, recorder and audio engine made the request"
    )

    @field_validator("language")
    @classmethod
    def _language(cls, v: str) -> str:
        """Accept only the supported transcription language tags or automatic detection."""
        if not is_supported_language(v):
            raise ValueError("unsupported language")
        return v


class SessionListItem(BaseModel):
    """A history row with progress state and pointers to available results."""
    id: str
    title: str | None = None
    status: SessionState
    created_at: datetime
    latest_report_version: int | None = None
    error_code: str | None = None
    interview_id: str | None = Field(None, description="Set for sessions made from an AI interview")
    counted: bool | None = Field(
        None, description="Did the session end (cancelled or failed) still holding a unit; null n/a"
    )


class SessionList(BaseModel):
    """A page of history rows and the cursor to request older entries."""
    items: list[SessionListItem]
    next_cursor: str | None = None


class Flags(BaseModel):
    """Milestones showing which inputs are available for the coding pipeline."""
    transcript_ready: bool
    speaker_confirmed: bool
    rating_submitted: bool
    has_rating: bool


class SessionErrorInfo(BaseModel):
    """A failure reason clients can use to choose an error message or recovery action."""
    code: str


class SessionDetail(BaseModel):
    """A progress snapshot with input milestones, recovery details and related URLs."""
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
        None, description="Did the session end (cancelled or failed) still holding a unit; null n/a"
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
            "failed free run, cost nothing against the monthly evaluation cap."
        ),
    )
    created_at: datetime
    updated_at: datetime
    links: dict[str, str]


def _counted(s: SessionDoc) -> bool | None:
    """Read whether the session still holds a monthly unit after cancel or failure, if either."""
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
    """Open a session for new inputs or link it to a completed practice interview."""
    result, replayed = session_creation.create_session(
        request.app.state.db, request.app.state.presets, request.app.state.scenarios,
        user.uid, client_info(request, body.client), datetime.now(UTC),
        coded_span=body.coded_span, language=body.language, n_runs=body.n_runs,
        preset=body.preset, title=body.title, interview_id=body.interview_id,
        # Client metadata can change between requests with the same idempotency key.
        body_json=body.model_dump_json(exclude={"client"}),
        idempotency_key=idempotency_key,
    )
    if replayed:
        response.headers["Idempotent-Replayed"] = "true"
    return CreateSessionResponse(session=result)


@router.get(
    "",
    operation_id="listSessions",
    response_model=SessionList,
    summary="The caller's sessions, newest first (in-flight and failed included)",
    description=(
        "Not strictly read-only: a session whose pipeline has stalled past its deadline is marked "
        "`failed` here (lazily, in a transaction that yields to a finished task), in addition to "
        "the scheduled server sweep. Sessions being deleted are skipped without shortening "
        "the page. "
        "`next_cursor` is an opaque position and stays valid if its session is deleted."
    ),
)
def list_sessions(
    request: Request,
    user: User,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
) -> SessionList:
    """Page through your sessions, including work in progress and failed attempts."""
    page = session_lifecycle.list_sessions(
        request.app.state.db, user.uid, request.app.state.settings,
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
    """Check processing progress, recovery options and links to available artifacts."""
    s, st = session_lifecycle.get_session(
        request.app.state.db, user.uid, id, request.app.state.settings, request.app.state.clock,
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
    """The resumed processing state and the new job ID when coding restarts."""
    session: SessionRef
    run_id: str | None = Field(
        None, description="The new run; null when the failed step was not `run` or the retry queued"
    )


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
        "preset, n_runs and span, re-charging the month when a refund released the unit; "
        "when no run slot is free it queues instead (`status` `queued`, `run_id` null), paid "
        "and counted now (429 `monthly_cap_reached`: a refused retry is not counted)."
    ),
)
def retry_session(id: ResourceId, request: Request, user: User) -> RetryStarted:
    """Resume processing from the failed step if the session can still be retried."""
    status, run_id = pipeline_start.retry_session(
        request.app.state.db, request.app.state.db.blobs, request.app.state.queue,
        request.app.state.settings, request.app.state.presets, user.uid, id,
        getattr(request.state, "request_id", None),
    )
    return RetryStarted(session=SessionRef(id=id, status=status), run_id=run_id)


def _start_next(request: Request, uid: str) -> None:
    """Start the user's oldest queued session now that a run slot may be free."""
    s = request.app.state
    pipeline_start.start_next_queued(s.db, s.queue, s.settings, uid)


class CancelResult(BaseModel):
    """Whether stopping processing consumed a unit of the caller's monthly allowance."""
    counted: bool = Field(description="Did the session hold a unit of the monthly limit at cancel")


@router.post(
    "/{id}/cancel",
    operation_id="cancelSession",
    response_model=CancelResult,
    summary="Cancel a session that is still being processed",
    description=(
        "Moves a session in any in-progress state (`created` ... `running`) to the terminal "
        "`cancelled` state in one transaction; workers stop at their next check and nothing is "
        "deleted. `counted` says whether the session holds a charged unit (a refunded one, or an "
        "interview session, never counts); a cancel itself charges and refunds nothing. Repeating "
        "it answers 200 with the same `counted`. Never 429, even over the cap. `report_ready` and "
        "`failed` are 409 `invalid_state`; `deleting`, unknown or another user's is 404."
    ),
)
def cancel_session(id: ResourceId, request: Request, user: User) -> CancelResult:
    """Stop processing and find out whether the session holds a unit of the monthly allowance."""
    counted = session_lifecycle.request_cancel(request.app.state.db, user.uid, id)
    _start_next(request, user.uid)  # the cancel may have freed a run slot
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
    """Permanently remove the session and its artifacts while retaining usage counters."""
    try:
        request_delete(
            request.app.state.db, request.app.state.db.blobs, user.uid, id,
            request.app.state.queue, request.app.state.clock,
            getattr(request.state, "request_id", None),
        )
    finally:
        _start_next(request, user.uid)  # the delete frees the run slot before storage cleanup
    return Response(status_code=204)
