"""Session creation, retained idempotent responses and atomic interview links."""

import hashlib
from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from uuid import uuid4

from onolys_engine import CodedSpan
from pydantic import BaseModel

from onolys_api.external.firestore.store import (
    ConflictError,
    Db,
    NotFoundError,
    in_transaction,
    owned,
)
from onolys_api.pipeline.engine import coded_span_error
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
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError
from onolys_api.utils.http import ClientInfo
from onolys_api.voice import docs as interview_docs


class InterviewLinkOutcome(StrEnum):
    """Whether the interview can be attached to a coding session."""

    LINKED = "linked"
    NOT_ENDED = "not_ended"
    ALREADY_LINKED = "already_linked"
    REFUNDED = "refunded"


class SessionRef(BaseModel):
    """The ID and state clients use to follow processing for the affected session."""
    id: str
    status: SessionState


class CreateSessionResponse(BaseModel):
    """Acknowledgement clients can use to continue uploading inputs or follow processing."""
    session: SessionRef


def _replay_target_alive(db: Db, uid: str, doc: IdempotencyDoc) -> bool:
    """A replay must not hand back the id of a session that has since been deleted."""
    try:
        sid = doc.response["session"]["id"]
        return sessions_docs.get_session(db, uid, sid).state != SESSION_DELETING
    except (NotFoundError, KeyError, TypeError):
        return False


def _replay(doc: IdempotencyDoc, body_hash: str) -> tuple[SessionRef, bool]:
    """Use the saved response only when the new request has the same body hash."""
    if doc.body_hash != body_hash:
        raise ApiError(
            ErrorCode.CONFLICT,
            detail=(
                f"Idempotency-Key from {doc.created_at.isoformat()} reused for a different request"
            ),
        )
    return SessionRef.model_validate(doc.response.get("session")), True


def _interview_scenario(db: Db, scenarios: Mapping[str, dict], uid: str, iid: str) -> dict:
    """Read the scenario behind an owned practice conversation or raise if it was removed."""
    interview = interview_docs.get_interview(db, uid, iid)  # NotFoundError -> 404
    scenario = scenarios.get(interview.scenario_id)
    if scenario is None:
        raise ApiError(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"scenario for interview {iid} is no longer in the catalog",
        )
    return scenario


def _create_for_interview(
    db: Db,
    scenarios: Mapping[str, dict],
    iid: str,
    uid: str,
    sid: str,
    session: SessionDoc,
    status: SessionStatusDoc,
    now: datetime,
) -> SessionRef | None:
    """Write the session, its link and the prefilled rating draft in one db transaction.
    Returns the caller's own session when the interview is already linked to one that is still
    in the upload phase (a retry after a lost response); None when this call linked it."""
    scenario = _interview_scenario(db, scenarios, uid, iid)
    session.interview_id = iid
    session.language = scenario["language"]
    session.title = session.title or scenario["public"]["title"]
    draft = RatingDraftDoc(card={"change_goal": scenario["change_goal"]}, updated_at=now)
    outcome = create_session_for_interview(db, uid, iid, sid, session, status, draft)
    if outcome is InterviewLinkOutcome.NOT_ENDED:
        raise ApiError(ErrorCode.INVALID_STATE, detail=f"interview {iid} has not ended yet")
    if outcome is InterviewLinkOutcome.REFUNDED:
        raise ApiError(
            ErrorCode.INVALID_STATE, detail=f"interview {iid} was refunded (very short)"
        )
    if outcome is InterviewLinkOutcome.ALREADY_LINKED:
        existing = _linked_session(db, uid, iid)
        if existing is not None:
            return existing
        raise ApiError(
            ErrorCode.CONFLICT, detail=f"interview {iid} already has a session, not new {sid}"
        )
    return None


def _linked_session(db: Db, uid: str, iid: str) -> SessionRef | None:
    """Reuse an interview's existing session only while it still accepts uploads."""
    try:
        sid = interview_docs.get_interview(db, uid, iid).session_id
        s = sessions_docs.get_session(db, uid, sid) if sid else None
    except NotFoundError:
        return None
    if s is None or s.state not in UPLOAD_STATES:
        return None
    return SessionRef(id=s.id, status=s.state)


def create_session(
    db: Db,
    presets: PresetResolver,
    scenarios: Mapping[str, dict],
    uid: str,
    client: ClientInfo,
    now: datetime,
    *,
    coded_span: CodedSpan | None,
    language: str,
    n_runs: int,
    preset: str | None,
    title: str | None,
    interview_id: str | None,
    body_json: str,
    idempotency_key: str | None = None,
) -> tuple[SessionRef, bool]:
    """Create or replay a session; the boolean marks an idempotency-key replay.
    A time span over the coded limit is refused here (422), before anything is stored or
    charged; its shape (complete range, start before end, no negative bound) is checked by
    `CodedSpan` when the request is parsed."""
    if code := coded_span_error(coded_span):
        raise ApiError(code)
    body_hash = hashlib.sha256(body_json.encode()).hexdigest()

    if idempotency_key:
        prior = sessions_docs.get_idempotency(db, uid, idempotency_key)
        if prior is not None and now - prior.created_at < IDEMPOTENCY_TTL:
            if _replay_target_alive(db, uid, prior):
                return _replay(prior, body_hash)
            # Its session was deleted: start afresh.
            sessions_docs.delete_idempotency(db, uid, idempotency_key)
        elif prior is not None:
            sessions_docs.delete_idempotency(db, uid, idempotency_key)  # expired

    stt_language = language
    if interview_id is not None:
        # 404 for a foreign or missing interview (never reveals another user's id); its scenario
        # decides the language, and a scenario removed since is not a usable source
        scenario = _interview_scenario(db, scenarios, uid, interview_id)
        stt_language = scenario["language"]
    try:
        preset, stt = presets.resolve(preset, stt_language)
    except UnknownPreset as e:
        raise ApiError(
            ErrorCode.INVALID_PARAMETERS,
            detail=(
                f"preset ({len(preset or '')} characters) is unavailable for session creation with a language tag of {len(stt_language)} characters"  # noqa: E501
            ),
            exc=e,
        ) from None

    sid = uuid4().hex
    session = SessionDoc(
        uid=uid,
        title=title,
        language=language,
        stt=stt,
        n_runs=n_runs,
        coded_span=coded_span,
        preset=preset,
        client=client,
        created_at=now,
        updated_at=now,
    )
    status = SessionStatusDoc(uid=uid, updated_at=now)
    if interview_id is None:
        sessions_docs.create_session(db, uid, sid, session, status)
    elif existing := _create_for_interview(
        db, scenarios, interview_id, uid, sid, session, status, now
    ):
        return existing, False  # nothing new was written
    result = SessionRef(id=sid, status=SESSION_CREATED)

    if idempotency_key:
        stored = IdempotencyDoc(
            body_hash=body_hash,
            response={"session": result.model_dump(mode="json")},
            created_at=now,
        )
        if not sessions_docs.put_idempotency(db, uid, idempotency_key, stored):
            # lost a race with the same key: drop our session, answer with the winner's
            sessions_docs.delete_session(db, uid, sid)
            if interview_id is not None:  # give the interview back: this call linked nothing
                interview_docs.update_interview(db, uid, interview_id, {"session_id": None})
            winner = sessions_docs.get_idempotency(db, uid, idempotency_key)
            if winner is not None:
                return _replay(winner, body_hash)
    return result, False


def create_session_for_interview(
    db: Db, uid: str, iid: str, sid: str, session: SessionDoc, status: SessionStatusDoc,
    draft: RatingDraftDoc,
) -> InterviewLinkOutcome:  # fmt: skip
    """Link an eligible interview and insert its session, status and draft atomically."""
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
            return InterviewLinkOutcome.NOT_ENDED
        if data.get("refunded"):
            return InterviewLinkOutcome.REFUNDED
        if data.get("session_id"):
            return InterviewLinkOutcome.ALREADY_LINKED
        if sref.get(transaction=txn).exists or stref.get(transaction=txn).exists:
            raise ConflictError()
        txn.create(sref, session.to_store())
        txn.create(stref, status.to_store())
        txn.set(dref, draft.to_store())
        txn.update(iref, {"session_id": sid})
        return InterviewLinkOutcome.LINKED

    return in_transaction(db, txn_fn)
