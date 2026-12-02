"""Named document operations using shared ownership, queries, and writes."""

from typing import Any

from google.api_core.exceptions import Aborted, AlreadyExists
from google.api_core.retry import Retry, if_exception_type
from google.cloud import firestore
from onolys_engine import Transcript

from onolys_api.data import blobs as blob_data
from onolys_api.data.models import (
    IdempotencyDoc,
    RecordingDoc,
    SessionDoc,
    SessionStatusDoc,
    TranscriptDoc,
    UserDoc,
    utcnow,
)
from onolys_api.data.store import (
    ConflictError,
    Db,
    NotFoundError,
    Page,
    create_doc,
    get_doc,
    query,
    set_doc,
)
from onolys_api.data.store import load as _load
from onolys_api.data.store import owned as _owned
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.constants import SESSION_DELETING


def top_ref(db: Db, name: str, doc_id: str):
    return db.client.document(paths.document(name, doc_id))


def child_ref(db: Db, parent, name: str, doc_id: str):
    return db.client.document(paths.document(name, doc_id, parent.path))


def _owned_session(db: Db, uid: str, sid: str, missing_ok: bool = False):
    ref = top_ref(db, c.SESSIONS_COLLECTION, sid)
    return ref, _owned(ref, uid, missing_ok)


def _owned_status(db: Db, uid: str, sid: str, missing_ok: bool = False):
    ref = top_ref(db, c.SESSION_STATUS_COLLECTION, sid)
    return ref, _owned(ref, uid, missing_ok)


def session_ref(db: Db, uid: str, sid: str):
    return _owned_session(db, uid, sid)[0]


def create_child(
    db: Db, uid: str, sid: str, ref, data: dict[str, Any], *, exclusive: bool
) -> None:
    operation = create_doc if exclusive else set_doc
    operation(db, ref.path, data, uid)


def get_user(db: Db, uid: str) -> UserDoc | None:
    return optional_doc(db, paths.document(c.USERS_COLLECTION, uid), UserDoc, uid)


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
    sref = top_ref(db, c.SESSIONS_COLLECTION, sid)
    stref = top_ref(db, c.SESSION_STATUS_COLLECTION, sid)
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
        stref = top_ref(db, c.SESSION_STATUS_COLLECTION, sid)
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
        visible=lambda doc: doc.state != SESSION_DELETING,
    )


def delete_session(db: Db, uid: str, sid: str) -> bool:
    sref, ssnap = _owned_session(db, uid, sid, missing_ok=True)
    stref, stsnap = _owned_status(db, uid, sid, missing_ok=True)
    if ssnap is not None:
        db.client.recursive_delete(sref)
    if stsnap is not None:
        stref.delete()
    return ssnap is not None or stsnap is not None


def add_recording(db: Db, uid: str, sid: str, rid: str, rec: RecordingDoc) -> None:
    ref = child_ref(db, session_ref(db, uid, sid), c.RECORDINGS_COLLECTION, rid)
    create_child(db, uid, sid, ref, rec.to_store(), exclusive=False)


def list_recordings(db: Db, uid: str, sid: str) -> list[RecordingDoc]:
    return query(db, paths.child_collection(sid, c.RECORDINGS_COLLECTION), RecordingDoc, uid).items


def put_transcript(db: Db, uid: str, sid: str, tid: str, transcript: Transcript) -> None:
    ref = child_ref(db, session_ref(db, uid, sid), c.TRANSCRIPTS_COLLECTION, tid)
    session_language = get_session(db, uid, sid).language
    pointer = blob_data.pack(
        db.blobs, paths.transcript_key(uid, sid), transcript.model_dump(mode="json")
    )
    doc = TranscriptDoc.build(transcript, pointer, session_language)
    try:
        create_child(db, uid, sid, ref, doc.to_store(), exclusive=False)
    except NotFoundError:
        blob_data.drop(db.blobs, pointer)  # the session went away while the blob was written
        raise


def get_transcript(db: Db, uid: str, sid: str, tid: str, resolve: bool = True) -> TranscriptDoc:
    doc = get_doc(db, paths.child(sid, c.TRANSCRIPTS_COLLECTION, tid), TranscriptDoc, uid)
    if resolve and doc.pointer is not None:
        doc.transcript = Transcript.model_validate(blob_data.unpack(db.blobs, doc.pointer))
    return doc


def get_idempotency(db: Db, uid: str, key: str) -> IdempotencyDoc | None:
    ref = db.client.document(paths.idempotency(uid, key))
    snap = _owned(ref, uid, missing_ok=True)
    return _load(IdempotencyDoc, snap) if snap is not None else None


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


def optional_doc(db: Db, path: str, model, uid: str):
    return get_doc(db, path, model, uid, missing_ok=True)
