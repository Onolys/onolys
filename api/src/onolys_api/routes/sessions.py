"""`/v1/sessions`: create (idempotent), list, get. Mutations return 202 with ids."""

import hashlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from onolys_engine import CodedSpan
from pydantic import BaseModel, ConfigDict, Field, field_validator

from onolys_api import constants, logs
from onolys_api.adapters.error_map import kind_for_code
from onolys_api.audio.rules import CANONICAL_TYPES
from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.client_info import client_info
from onolys_api.constants import STATE_PROGRESS
from onolys_api.data.models import (
    ClientInfo,
    FailureKind,
    IdempotencyDoc,
    RatingDraftDoc,
    SessionCancel,
    SessionDoc,
    SessionError,
    SessionState,
    SessionStatusDoc,
    retry_allowed,
)
from onolys_api.data.paths import original_key, staging_key
from onolys_api.errors import ApiError, ErrorResponse
from onolys_api.jobs.queue import TaskPayload
from onolys_api.presets import UnknownPreset
from onolys_api.repo.base import NotFoundError
from onolys_api.routes.ids import ResourceId
from onolys_api.routes.runs import RunRequest, begin_run
from onolys_api.sessions.deletion import delete_session_data
from onolys_api.sessions.state import (
    advance,
    check_transition,
    has_final_report,
    invalid_state,
)
from onolys_api.sessions.sweep import UPLOAD_STATES, settle_if_stale
from onolys_api.transcription.transcript import is_supported_language
from onolys_api.usage import limits as caps
from onolys_api.usage.limits import LimitDefaults

IDEMPOTENCY_TTL = timedelta(hours=24)
MAX_KEY_LEN = 200

ERRORS = {"default": {"model": ErrorResponse, "description": "Error"}}
router = APIRouter(prefix="/sessions", tags=["sessions"], responses=ERRORS)
User = Annotated[AuthUser, Depends(current_user)]


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    coded_span: CodedSpan | None = Field(
        None, description="Half-open milliseconds or zero-based turn range; null codes all turns."
    )
    language: str = Field("auto", description="BCP-47 tag or `auto`")
    n_runs: int = Field(1, ge=1, le=5)
    preset: str | None = Field(None, max_length=64, description="Allowlisted preset name")
    title: str | None = Field(None, max_length=200)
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
        if not is_supported_language(v):
            raise ValueError("unsupported language")
        return v


class SessionRef(BaseModel):
    id: str
    status: SessionState


class CreateSessionResponse(BaseModel):
    session: SessionRef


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


def _body_hash(body: CreateSessionRequest) -> str:
    # `client` (web build, recorder, engine) changes with a redeploy: a replay is the same request
    return hashlib.sha256(body.model_dump_json(exclude={"client"}).encode()).hexdigest()


def _replay_target_alive(repo, uid: str, doc: IdempotencyDoc) -> bool:
    """A replay must not hand back the id of a session that has since been deleted."""
    try:
        sid = doc.response["session"]["id"]
        return repo.get_session(uid, sid).state != "deleting"
    except (NotFoundError, KeyError, TypeError):
        return False


def _replay(doc: IdempotencyDoc, body_hash: str, response: Response) -> CreateSessionResponse:
    if doc.body_hash != body_hash:
        raise ApiError.of(409, "conflict", "Idempotency-Key was used with a different request.")
    response.headers["Idempotent-Replayed"] = "true"
    return CreateSessionResponse.model_validate(doc.response)


def _interview_scenario(request: Request, uid: str, iid: str) -> dict:
    interview = request.app.state.repo.get_interview(uid, iid)  # NotFoundError -> 404
    scenario = request.app.state.scenarios.get(interview.scenario_id)
    if scenario is None:
        raise ApiError.of(422, "invalid_parameters", "interview_id: its scenario is gone")
    return scenario


def _create_for_interview(
    request: Request,
    body: CreateSessionRequest,
    uid: str,
    sid: str,
    session: SessionDoc,
    status: SessionStatusDoc,
    now: datetime,
) -> SessionRef | None:
    """Write the session, its link and the prefilled rating draft in one repo transaction.
    Returns the caller's own session when the interview is already linked to one that is still
    in the upload phase (a retry after a lost response); None when this call linked it."""
    assert body.interview_id is not None
    repo = request.app.state.repo
    scenario = _interview_scenario(request, uid, body.interview_id)
    session.interview_id = body.interview_id
    session.language = scenario["language"]
    session.title = body.title or scenario["public"]["title"]
    draft = RatingDraftDoc(card={"change_goal": scenario["change_goal"]}, updated_at=now)
    outcome = repo.create_session_for_interview(uid, body.interview_id, sid, session, status, draft)
    if outcome == "not_ended":
        raise ApiError.of(409, "invalid_state", "The interview has not ended yet.")
    if outcome == "refunded":
        raise ApiError.of(409, "invalid_state", "A refunded (very short) interview cannot be used.")
    if outcome == "already_linked":
        existing = _linked_session(repo, uid, body.interview_id)
        if existing is not None:
            return existing
        raise ApiError.of(409, "conflict", "The interview already has a session.")
    return None


def _linked_session(repo, uid: str, iid: str) -> SessionRef | None:
    try:
        sid = repo.get_interview(uid, iid).session_id
        s = repo.get_session(uid, sid) if sid else None
    except NotFoundError:
        return None
    if s is None or s.state not in UPLOAD_STATES:
        return None
    return SessionRef(id=s.id, status=s.state)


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
    repo = request.app.state.repo
    uid = user.uid
    body_hash = _body_hash(body)
    now = datetime.now(UTC)

    if idempotency_key:
        prior = repo.get_idempotency(uid, idempotency_key)
        if prior is not None and now - prior.created_at < IDEMPOTENCY_TTL:
            if _replay_target_alive(repo, uid, prior):
                return _replay(prior, body_hash, response)
            repo.delete_idempotency(uid, idempotency_key)  # its session was deleted: start afresh
        elif prior is not None:
            repo.delete_idempotency(uid, idempotency_key)  # expired

    language = body.language
    if body.interview_id is not None:
        # 404 for a foreign or missing interview (never reveals another user's id); its scenario
        # decides the language, and a scenario removed since is not a usable source
        scenario = _interview_scenario(request, uid, body.interview_id)
        language = scenario["language"]
    try:
        preset, stt = request.app.state.presets.resolve(body.preset, language)
    except UnknownPreset as e:
        raise ApiError.of(422, "invalid_parameters", f"preset: {e}") from None

    sid = uuid4().hex
    session = SessionDoc(
        uid=uid,
        title=body.title,
        language=body.language,
        stt=stt,
        n_runs=body.n_runs,
        coded_span=body.coded_span,
        preset=preset,
        client=client_info(request, body.client),
        created_at=now,
        updated_at=now,
    )
    status = SessionStatusDoc(uid=uid, updated_at=now)
    if body.interview_id is None:
        repo.create_session(uid, sid, session, status)
    elif (existing := _create_for_interview(request, body, uid, sid, session, status, now)):
        return CreateSessionResponse(session=existing)  # a retry: nothing new was written
    result = CreateSessionResponse(session=SessionRef(id=sid, status="created"))

    if idempotency_key:
        stored = IdempotencyDoc(
            body_hash=body_hash, response=result.model_dump(mode="json"), created_at=now
        )
        if not repo.put_idempotency(uid, idempotency_key, stored):
            # lost a race with the same key: drop our session, answer with the winner's
            repo.delete_session(uid, sid)
            if body.interview_id is not None:  # give the interview back: this call linked nothing
                repo.update_interview(uid, body.interview_id, {"session_id": None})
            winner = repo.get_idempotency(uid, idempotency_key)
            if winner is not None:
                return _replay(winner, body_hash, response)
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
    try:
        page = request.app.state.repo.list_sessions(user.uid, limit=limit, cursor=cursor)
    except NotFoundError:
        raise ApiError.of(422, "invalid_parameters", "cursor: invalid cursor") from None
    repo, settings = request.app.state.repo, request.app.state.settings
    now = request.app.state.clock()
    sessions = [settle_if_stale(repo, s, now, settings) for s in page.items]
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
        for s in sessions
        if s.state != "deleting"  # one that began deleting since the page was read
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
    repo = request.app.state.repo
    s = repo.get_session(user.uid, id)
    s = settle_if_stale(repo, s, request.app.state.clock(), request.app.state.settings)
    if s.state == "deleting":
        raise NotFoundError()
    st = repo.get_status(user.uid, id)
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
    repo, uid = request.app.state.repo, user.uid
    s = repo.get_session(uid, id)  # 404 for another user's or an unknown session
    if s.state == "deleting":
        raise NotFoundError()
    defaults = LimitDefaults.from_settings(request.app.state.settings)
    logs.emit("session_cancel_requested", from_state=s.state)
    try:
        outcome = repo.cancel_session(uid, id, caps.utc_date(), defaults)
    except NotFoundError:
        raise  # -> 404
    except Exception as e:
        logs.emit("session_cancel_failed", logging.ERROR, exc_class=type(e).__name__)
        raise
    if outcome[0] == "invalid":
        raise invalid_state()
    return CancelResult(counted=outcome[1])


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
    repo, blobs = request.app.state.repo, request.app.state.blobs
    rid = getattr(request.state, "request_id", None)
    s = repo.get_session(user.uid, id)  # 404 for another user's or an unknown session
    if s.state != "deleting":
        advance(repo, user.uid, id, to="deleting")
    try:
        delete_session_data(repo, blobs, user.uid, id, rid)
    except Exception as e:
        logs.emit(
            "session_delete_failed",
            logging.ERROR,
            session_id=id,
            exc_class=type(e).__name__,
            request_id=rid,
        )
        queue = getattr(request.app.state, "queue", None)
        try:
            if queue is not None:
                # unique name per attempt: Cloud Tasks would drop a repeat of `{sid}-delete`
                at = int(request.app.state.clock().timestamp())
                queue.enqueue(
                    TaskPayload(kind="delete", uid=user.uid, sid=id, request_id=rid, n=at)
                )
        except Exception as qe:
            logs.emit(
                "delete_enqueue_failed",
                logging.ERROR,
                session_id=id,
                exc_class=type(qe).__name__,
                request_id=rid,
            )
        raise ApiError.of(
            503, "upstream_unavailable", "Deletion is in progress; it will finish shortly."
        ) from None
    return Response(status_code=204)
