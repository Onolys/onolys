"""Session creation, retained idempotent responses and atomic interview links."""

import hashlib
from collections.abc import Mapping
from datetime import datetime
from typing import Literal
from uuid import uuid4

from onolys_engine import CodedSpan
from pydantic import BaseModel, ConfigDict, Field, field_validator

from onolys_api.external.firestore.store import (
    ConflictError,
    Db,
    NotFoundError,
    in_transaction,
    owned,
)
from onolys_api.pipeline.presets import PresetResolver, UnknownPreset
from onolys_api.rating.docs import RatingDraftDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import IdempotencyDoc, SessionDoc, SessionStatusDoc
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.constants import (
    IDEMPOTENCY_TTL,
    SESSION_CREATED,
    SESSION_DELETING,
    UPLOAD_STATES,
    SessionState,
)
from onolys_api.utils.errors import ApiError
from onolys_api.utils.http import ClientInfo
from onolys_api.utils.transcript_input import is_supported_language
from onolys_api.voice import docs as interview_docs

InterviewLinkOutcome = Literal["linked", "not_ended", "already_linked", "refunded"]


class CreateSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    coded_span: CodedSpan | None = Field(
        None, description="Half-open milliseconds or zero-based turn range; null codes all turns."
    )
    language: str = Field("auto", description="BCP-47 tag or `auto`")
    n_runs: int = Field(1, ge=1, le=5)
    preset: str | None = Field(None, max_length=64, description="Allowlisted preset name")
    title: str | None = Field(None, max_length=c.SESSION_TITLE_MAX_CHARS)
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


def _body_hash(body: CreateSessionRequest) -> str:
    # `client` (web build, recorder, engine) changes with a redeploy: a replay is the same request
    return hashlib.sha256(body.model_dump_json(exclude={"client"}).encode()).hexdigest()


def _replay_target_alive(db: Db, uid: str, doc: IdempotencyDoc) -> bool:
    """A replay must not hand back the id of a session that has since been deleted."""
    try:
        sid = doc.response["session"]["id"]
        return sessions_docs.get_session(db, uid, sid).state != SESSION_DELETING
    except (NotFoundError, KeyError, TypeError):
        return False


def _replay(doc: IdempotencyDoc, body_hash: str) -> tuple[CreateSessionResponse, bool]:
    if doc.body_hash != body_hash:
        raise ApiError.of(409, "conflict", "Idempotency-Key was used with a different request.")
    return CreateSessionResponse.model_validate(doc.response), True


def _interview_scenario(db: Db, scenarios: Mapping[str, dict], uid: str, iid: str) -> dict:
    interview = interview_docs.get_interview(db, uid, iid)  # NotFoundError -> 404
    scenario = scenarios.get(interview.scenario_id)
    if scenario is None:
        raise ApiError.of(422, "invalid_parameters", "interview_id: its scenario is gone")
    return scenario


def _create_for_interview(
    db: Db,
    scenarios: Mapping[str, dict],
    body: CreateSessionRequest,
    uid: str,
    sid: str,
    session: SessionDoc,
    status: SessionStatusDoc,
    now: datetime,
) -> SessionRef | None:
    """Write the session, its link and the prefilled rating draft in one db transaction.
    Returns the caller's own session when the interview is already linked to one that is still
    in the upload phase (a retry after a lost response); None when this call linked it."""
    assert body.interview_id is not None
    scenario = _interview_scenario(db, scenarios, uid, body.interview_id)
    session.interview_id = body.interview_id
    session.language = scenario["language"]
    session.title = body.title or scenario["public"]["title"]
    draft = RatingDraftDoc(card={"change_goal": scenario["change_goal"]}, updated_at=now)
    outcome = create_session_for_interview(db, uid, body.interview_id, sid, session, status, draft)
    if outcome == "not_ended":
        raise ApiError.of(409, "invalid_state", "The interview has not ended yet.")
    if outcome == "refunded":
        raise ApiError.of(409, "invalid_state", "A refunded (very short) interview cannot be used.")
    if outcome == "already_linked":
        existing = _linked_session(db, uid, body.interview_id)
        if existing is not None:
            return existing
        raise ApiError.of(409, "conflict", "The interview already has a session.")
    return None


def _linked_session(db: Db, uid: str, iid: str) -> SessionRef | None:
    try:
        sid = interview_docs.get_interview(db, uid, iid).session_id
        s = sessions_docs.get_session(db, uid, sid) if sid else None
    except NotFoundError:
        return None
    if s is None or s.state not in UPLOAD_STATES:
        return None
    return SessionRef(id=s.id, status=s.state)


def create_session(
    db: Db, presets: PresetResolver, scenarios: Mapping[str, dict], uid: str,
    body: CreateSessionRequest, client: ClientInfo, now: datetime,
    idempotency_key: str | None = None,
) -> tuple[CreateSessionResponse, bool]:
    """Create or replay a session; the boolean marks an idempotency-key replay."""
    body_hash = _body_hash(body)

    if idempotency_key:
        prior = sessions_docs.get_idempotency(db, uid, idempotency_key)
        if prior is not None and now - prior.created_at < IDEMPOTENCY_TTL:
            if _replay_target_alive(db, uid, prior):
                return _replay(prior, body_hash)
            # Its session was deleted: start afresh.
            sessions_docs.delete_idempotency(db, uid, idempotency_key)
        elif prior is not None:
            sessions_docs.delete_idempotency(db, uid, idempotency_key)  # expired

    language = body.language
    if body.interview_id is not None:
        # 404 for a foreign or missing interview (never reveals another user's id); its scenario
        # decides the language, and a scenario removed since is not a usable source
        scenario = _interview_scenario(db, scenarios, uid, body.interview_id)
        language = scenario["language"]
    try:
        preset, stt = presets.resolve(body.preset, language)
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
        client=client,
        created_at=now,
        updated_at=now,
    )
    status = SessionStatusDoc(uid=uid, updated_at=now)
    if body.interview_id is None:
        sessions_docs.create_session(db, uid, sid, session, status)
    elif (existing := _create_for_interview(db, scenarios, body, uid, sid, session, status, now)):
        return CreateSessionResponse(session=existing), False  # nothing new was written
    result = CreateSessionResponse(session=SessionRef(id=sid, status=SESSION_CREATED))

    if idempotency_key:
        stored = IdempotencyDoc(
            body_hash=body_hash, response=result.model_dump(mode="json"), created_at=now
        )
        if not sessions_docs.put_idempotency(db, uid, idempotency_key, stored):
            # lost a race with the same key: drop our session, answer with the winner's
            sessions_docs.delete_session(db, uid, sid)
            if body.interview_id is not None:  # give the interview back: this call linked nothing
                interview_docs.update_interview(db, uid, body.interview_id, {"session_id": None})
            winner = sessions_docs.get_idempotency(db, uid, idempotency_key)
            if winner is not None:
                return _replay(winner, body_hash)
    return result, False


def create_session_for_interview(
    db: Db, uid: str, iid: str, sid: str, session: SessionDoc, status: SessionStatusDoc,
    draft: RatingDraftDoc,
) -> InterviewLinkOutcome:  # fmt: skip
    if session.uid != uid or status.uid != uid:
        raise ValueError("document uid does not match the caller")
    iref = db.client.document(paths.document(c.INTERVIEWS_COLLECTION, iid))
    owned(iref, uid)  # 404 for a foreign or missing interview
    sref = db.client.document(paths.session(sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    dref = db.client.document(paths.child(sid, c.RATINGS_COLLECTION, c.RATING_DRAFT_ID))

    def txn_fn(txn) -> InterviewLinkOutcome:
        snap = iref.get(transaction=txn)
        data = snap.to_dict() or {}
        if not snap.exists or data.get("uid") != uid:
            raise NotFoundError()
        if data.get("state") != c.INTERVIEW_ENDED:
            return "not_ended"
        if data.get("refunded"):
            return "refunded"
        if data.get("session_id"):
            return "already_linked"
        if sref.get(transaction=txn).exists or stref.get(transaction=txn).exists:
            raise ConflictError()
        txn.create(sref, session.to_store())
        txn.create(stref, status.to_store())
        txn.set(dref, draft.to_store())
        txn.update(iref, {"session_id": sid})
        return "linked"

    return in_transaction(db, txn_fn)
