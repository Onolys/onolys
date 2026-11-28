"""Named document operations using shared ownership, queries, and writes."""

from datetime import datetime
from typing import Any

from google.api_core.exceptions import Aborted, AlreadyExists
from google.api_core.retry import Retry, if_exception_type
from google.cloud import firestore
from google.cloud.firestore_v1 import Increment
from onolys_engine import Transcript

from onolys_api import constants as c
from onolys_api.data import blobs as blob_data
from onolys_api.data import paths
from onolys_api.data.models import (
    ApiKeyDoc,
    IdempotencyDoc,
    InterviewDoc,
    RatingDoc,
    RatingDraftDoc,
    RecordingDoc,
    ReportDoc,
    RunDoc,
    SessionDoc,
    SessionStatusDoc,
    TranscriptDoc,
    UsageDoc,
    UserDoc,
    utcnow,
)
from onolys_api.data.store import (
    Db,
    create_doc,
    get_doc,
    query,
    query_unowned,
    set_doc,
    update_doc,
)
from onolys_api.data.store import load as _load
from onolys_api.data.store import owned as _owned
from onolys_api.repo.base import (
    ConflictError,
    NotFoundError,
    Page,
)


def _top(db: Db, name: str, doc_id: str):
    return db.client.document(paths.document(name, doc_id))


def _child(db: Db, parent, name: str, doc_id: str):
    return db.client.document(paths.document(name, doc_id, parent.path))


def _owned_session(db: Db, uid: str, sid: str, missing_ok: bool = False):
    ref = _top(db, c.SESSIONS_COLLECTION, sid)
    return ref, _owned(ref, uid, missing_ok)


def _owned_status(db: Db, uid: str, sid: str, missing_ok: bool = False):
    ref = _top(db, c.SESSION_STATUS_COLLECTION, sid)
    return ref, _owned(ref, uid, missing_ok)


def _session_ref(db: Db, uid: str, sid: str):
    return _owned_session(db, uid, sid)[0]


def _create_child(
    db: Db, uid: str, sid: str, ref, data: dict[str, Any], *, exclusive: bool
) -> None:
    operation = create_doc if exclusive else set_doc
    operation(db, ref.path, data, uid)


def _drop_pointer(db: Db, pointer) -> None:
    if pointer is not None:
        db.blobs.delete(pointer.key)


def get_user(db: Db, uid: str) -> UserDoc | None:
    return _optional(db, paths.document(c.USERS_COLLECTION, uid), UserDoc, uid)


def ensure_user(db: Db, uid: str) -> UserDoc:
    doc = UserDoc(id=uid)
    try:
        create_doc(db, paths.document(c.USERS_COLLECTION, uid), doc.to_store(), uid)
        return doc
    except ConflictError:
        return get_doc(db, paths.document(c.USERS_COLLECTION, uid), UserDoc, uid)


def create_session(
    db: Db, uid: str, sid: str, session: SessionDoc, status: SessionStatusDoc
) -> None:
    if session.uid != uid or status.uid != uid:
        raise ValueError("document uid does not match the caller")
    sref = _top(db, c.SESSIONS_COLLECTION, sid)
    stref = _top(db, c.SESSION_STATUS_COLLECTION, sid)
    if sref.get().exists or stref.get().exists:
        raise ConflictError()
    batch = db.client.batch()
    batch.create(sref, session.to_store())
    batch.create(stref, status.to_store())
    try:
        batch.commit()
    except AlreadyExists:
        raise ConflictError() from None


def get_session(db: Db, uid: str, sid: str) -> SessionDoc:
    return get_doc(db, paths.session(sid), SessionDoc, uid)


def get_status(db: Db, uid: str, sid: str) -> SessionStatusDoc:
    return get_doc(db, paths.document(c.SESSION_STATUS_COLLECTION, sid), SessionStatusDoc, uid)


def update_session(
    db: Db, uid: str, sid: str, fields: dict[str, Any], status: dict[str, Any] | None = None
) -> None:
    sref, _ = _owned_session(db, uid, sid)
    now = utcnow()
    batch = db.client.batch()
    batch.update(sref, {**fields, "updated_at": now})
    if status is not None:
        stref = _top(db, c.SESSION_STATUS_COLLECTION, sid)
        batch.set(stref, {**status, "uid": uid, "updated_at": now}, merge=True)
    Retry(predicate=if_exception_type(Aborted))(batch.commit)()


def list_sessions(db: Db, uid: str, limit: int = 20, cursor: str | None = None) -> Page[SessionDoc]:
    return query(
        db,
        paths.collection(c.SESSIONS_COLLECTION),
        SessionDoc,
        uid,
        order=(
            ("created_at", firestore.Query.DESCENDING),
            ("__name__", firestore.Query.DESCENDING),
        ),
        limit=max(1, min(limit, c.FIRESTORE_PAGE_LIMIT)),
        cursor=cursor,
        visible=lambda doc: doc.state != "deleting",
    )


def list_sessions_stuck(db: Db, state: str, before: datetime, limit: int) -> list[SessionDoc]:
    return query_unowned(
        db,
        paths.collection(c.SESSIONS_COLLECTION),
        SessionDoc,
        where=(("state", "==", state), ("stage_started_at", "<", before)),
        order=(("stage_started_at", firestore.Query.ASCENDING),),
        limit=limit,
    ).items


def delete_session(db: Db, uid: str, sid: str) -> bool:
    sref, ssnap = _owned_session(db, uid, sid, missing_ok=True)
    stref, stsnap = _owned_status(db, uid, sid, missing_ok=True)
    if ssnap is not None:
        db.client.recursive_delete(sref)
    if stsnap is not None:
        stref.delete()
    return ssnap is not None or stsnap is not None


def add_recording(db: Db, uid: str, sid: str, rid: str, rec: RecordingDoc) -> None:
    ref = _child(db, _session_ref(db, uid, sid), c.RECORDINGS_COLLECTION, rid)
    _create_child(db, uid, sid, ref, rec.to_store(), exclusive=False)


def list_recordings(db: Db, uid: str, sid: str) -> list[RecordingDoc]:
    return query(db, paths.child_collection(sid, c.RECORDINGS_COLLECTION), RecordingDoc, uid).items


def put_transcript(db: Db, uid: str, sid: str, tid: str, transcript: Transcript) -> None:
    ref = _child(db, _session_ref(db, uid, sid), c.TRANSCRIPTS_COLLECTION, tid)
    session_language = get_session(db, uid, sid).language
    pointer = blob_data.pack(
        db.blobs, paths.transcript_key(uid, sid), transcript.model_dump(mode="json")
    )
    doc = TranscriptDoc.build(transcript, pointer, session_language)
    try:
        _create_child(db, uid, sid, ref, doc.to_store(), exclusive=False)
    except NotFoundError:
        _drop_pointer(db, pointer)  # the session went away while the blob was written
        raise


def get_transcript(db: Db, uid: str, sid: str, tid: str, resolve: bool = True) -> TranscriptDoc:
    doc = get_doc(db, paths.child(sid, c.TRANSCRIPTS_COLLECTION, tid), TranscriptDoc, uid)
    if resolve and doc.pointer is not None:
        doc.transcript = Transcript.model_validate(blob_data.unpack(db.blobs, doc.pointer))
    return doc


def put_rating_revision(db: Db, uid: str, sid: str, rating_id: str, doc: RatingDoc) -> None:
    if rating_id == c.RATING_DRAFT_ID:
        raise ValueError("reserved rating id")
    ref = _child(db, _session_ref(db, uid, sid), c.RATINGS_COLLECTION, rating_id)
    _create_child(db, uid, sid, ref, doc.to_store(), exclusive=True)


def get_rating(db: Db, uid: str, sid: str, rating_id: str) -> RatingDoc:
    if rating_id == c.RATING_DRAFT_ID:
        raise NotFoundError()
    return get_doc(db, paths.child(sid, c.RATINGS_COLLECTION, rating_id), RatingDoc, uid)


def latest_rating(db: Db, uid: str, sid: str) -> RatingDoc | None:
    page = query(
        db,
        paths.child_collection(sid, c.RATINGS_COLLECTION),
        RatingDoc,
        uid,
        order=(("created_at", firestore.Query.DESCENDING),),
        limit=1,
    )
    return next((doc for doc in page.items if doc.id != c.RATING_DRAFT_ID), None)


def put_rating_draft(db: Db, uid: str, sid: str, draft: RatingDraftDoc) -> None:
    ref = _child(db, _session_ref(db, uid, sid), c.RATINGS_COLLECTION, c.RATING_DRAFT_ID)
    _create_child(db, uid, sid, ref, draft.to_store(), exclusive=False)


def get_rating_draft(db: Db, uid: str, sid: str) -> RatingDraftDoc | None:
    _session_ref(db, uid, sid)
    return _optional(
        db, paths.child(sid, c.RATINGS_COLLECTION, c.RATING_DRAFT_ID), RatingDraftDoc, uid
    )


def create_run(db: Db, uid: str, sid: str, run_id: str, run: RunDoc) -> None:
    if run.uid != uid:
        raise ValueError("document uid does not match the caller")
    ref = _child(db, _session_ref(db, uid, sid), c.RUNS_COLLECTION, run_id)
    _create_child(db, uid, sid, ref, run.to_store(), exclusive=True)


def get_run(db: Db, uid: str, sid: str, run_id: str) -> RunDoc:
    return get_doc(db, paths.child(sid, c.RUNS_COLLECTION, run_id), RunDoc, uid)


def update_run(db: Db, uid: str, sid: str, run_id: str, fields: dict[str, Any]) -> None:
    update_doc(db, paths.child(sid, c.RUNS_COLLECTION, run_id), fields, uid)


def list_runs(db: Db, uid: str, sid: str) -> list[RunDoc]:
    return sorted(
        query(db, paths.child_collection(sid, c.RUNS_COLLECTION), RunDoc, uid).items,
        key=lambda r: (r.started or utcnow(), r.run_id),
    )


def get_run_by_id(db: Db, uid: str, run_id: str) -> RunDoc:
    page = query(
        db, c.RUNS_COLLECTION, RunDoc, uid, group=True, where=(("run_id", "==", run_id),), limit=1
    )
    if not page.items:
        raise NotFoundError()
    return page.items[0]


def put_report(db: Db, uid: str, sid: str, report_id: str, doc: ReportDoc) -> None:
    ref = _child(db, _session_ref(db, uid, sid), c.REPORTS_COLLECTION, report_id)
    payload = doc.report or {}
    pointer = blob_data.pack(db.blobs, paths.report_key(uid, sid, report_id), payload)
    stored = doc.model_copy(update={"report": None if pointer else doc.report, "pointer": pointer})
    try:
        _create_child(db, uid, sid, ref, stored.to_store(), exclusive=False)
    except NotFoundError:
        _drop_pointer(db, pointer)
        raise


def _resolve_report(db: Db, doc: ReportDoc, resolve: bool) -> ReportDoc:
    if resolve and doc.pointer is not None:
        doc.report = blob_data.unpack(db.blobs, doc.pointer)
    return doc


def get_report(db: Db, uid: str, sid: str, report_id: str, resolve: bool = True) -> ReportDoc:
    return _resolve_report(
        db, get_doc(db, paths.child(sid, c.REPORTS_COLLECTION, report_id), ReportDoc, uid), resolve
    )


def get_report_by_version(
    db: Db, uid: str, sid: str, version: int, resolve: bool = True
) -> ReportDoc:
    page = query(
        db,
        paths.child_collection(sid, c.REPORTS_COLLECTION),
        ReportDoc,
        uid,
        where=(("version", "==", version),),
        limit=1,
    )
    if not page.items:
        raise NotFoundError()
    return _resolve_report(db, page.items[0], resolve)


def list_reports(db: Db, uid: str, sid: str) -> list[ReportDoc]:
    return sorted(
        query(
            db,
            paths.child_collection(sid, c.REPORTS_COLLECTION),
            ReportDoc,
            uid,
            projection=["version", "run_id", "created_at", "report_schema_version"],
        ).items,
        key=lambda r: r.version,
    )


def lookup_api_key_for_auth(db: Db, keyid: str) -> ApiKeyDoc | None:
    snap = _top(db, c.API_KEYS_COLLECTION, keyid).get()
    return _load(ApiKeyDoc, snap) if snap.exists else None


def create_api_key(db: Db, uid: str, keyid: str, doc: ApiKeyDoc) -> None:
    create_doc(db, paths.document(c.API_KEYS_COLLECTION, keyid), doc.to_store(), uid)


def active_api_key(db: Db, uid: str) -> ApiKeyDoc | None:
    return next(
        iter(
            query(
                db,
                paths.collection(c.API_KEYS_COLLECTION),
                ApiKeyDoc,
                uid,
                where=(("revoked_at", "==", None),),
                limit=1,
            ).items
        ),
        None,
    )


def revoke_api_key(db: Db, uid: str, keyid: str, at: datetime) -> None:
    update_doc(db, paths.document(c.API_KEYS_COLLECTION, keyid), {"revoked_at": at}, uid)


def mark_api_key_used(db: Db, uid: str, keyid: str, at: datetime) -> None:
    update_doc(db, paths.document(c.API_KEYS_COLLECTION, keyid), {"last_used_at": at}, uid)


def get_usage(db: Db, uid: str, date: str) -> UsageDoc:
    return _optional(db, paths.usage(uid, date), UsageDoc, uid) or UsageDoc(uid=uid, date=date)


def add_usage(db: Db, uid: str, date: str, runs: int = 0, tokens: int = 0) -> UsageDoc:
    set_doc(
        db,
        paths.usage(uid, date),
        {"uid": uid, "date": date, "runs": Increment(runs), "tokens": Increment(tokens)},
        uid,
        merge=True,
    )
    return get_doc(db, paths.usage(uid, date), UsageDoc, uid)


def get_usage_doc(db: Db, uid: str, date: str) -> UsageDoc:
    return get_usage(db, uid, date)


def create_interview(db: Db, uid: str, iid: str, doc: InterviewDoc) -> None:
    create_doc(db, paths.document(c.INTERVIEWS_COLLECTION, iid), doc.to_store(), uid)


def get_interview(db: Db, uid: str, iid: str) -> InterviewDoc:
    return get_doc(db, paths.document(c.INTERVIEWS_COLLECTION, iid), InterviewDoc, uid)


def list_open_interviews(db: Db, uid: str) -> list[InterviewDoc]:
    return query(
        db,
        paths.collection(c.INTERVIEWS_COLLECTION),
        InterviewDoc,
        uid,
        where=(("state", "in", ["created", "live"]),),
    ).items


def update_interview(db: Db, uid: str, iid: str, fields: dict[str, Any]) -> None:
    update_doc(db, paths.document(c.INTERVIEWS_COLLECTION, iid), fields, uid)


def get_idempotency(db: Db, uid: str, key: str) -> IdempotencyDoc | None:
    # The hash includes uid; older records need not carry a uid field.
    snap = db.client.document(paths.idempotency(uid, key)).get()
    if snap.exists and (snap.to_dict() or {}).get("uid", uid) != uid:
        raise NotFoundError()
    return _load(IdempotencyDoc, snap) if snap.exists else None


def put_idempotency(db: Db, uid: str, key: str, doc: IdempotencyDoc) -> bool:
    ref = db.client.document(paths.idempotency(uid, key))
    data = {**doc.to_store(), "uid": uid}
    try:
        Retry(predicate=if_exception_type(Aborted))(ref.create)(data)
        return True
    except AlreadyExists:
        return False


def delete_idempotency(db: Db, uid: str, key: str) -> None:
    if get_idempotency(db, uid, key) is not None:
        db.client.document(paths.idempotency(uid, key)).delete()


def _optional(db: Db, path: str, model, uid: str):
    return get_doc(db, path, model, uid, missing_ok=True)
