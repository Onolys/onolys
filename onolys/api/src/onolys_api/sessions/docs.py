"""Session document operations for ownership, queries, and writes."""

from typing import Any

from google.api_core.exceptions import Aborted, AlreadyExists
from google.api_core.retry import Retry, if_exception_type
from google.cloud import firestore
from google.cloud.firestore_v1 import FieldFilter
from onolys_engine import Transcript

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import (
    ConflictError,
    Db,
    NotFoundError,
    Page,
    child_ref,
    create_doc,
    get_doc,
    query,
    set_doc,
    top_ref,
)
from onolys_api.external.firestore.store import load as _load
from onolys_api.external.firestore.store import owned as _owned
from onolys_api.external.gcs import blobs as blob_data
from onolys_api.sessions.models import (
    IdempotencyDoc,
    RecordingDoc,
    SessionDoc,
    SessionStatusDoc,
    TranscriptDoc,
)
from onolys_api.utils import constants as c
from onolys_api.utils import paths
from onolys_api.utils.constants import SESSION_DELETING


def _owned_session(db: Db, uid: str, sid: str, missing_ok: bool = False):
    """Pair a private document reference with its owner-checked snapshot when present."""
    ref = top_ref(db, c.SESSIONS_COLLECTION, sid)
    return ref, _owned(ref, uid, missing_ok)


def _owned_status(db: Db, uid: str, sid: str, missing_ok: bool = False):
    """Pair the client-readable mirror reference with its owner-checked snapshot when present."""
    ref = top_ref(db, c.SESSION_STATUS_COLLECTION, sid)
    return ref, _owned(ref, uid, missing_ok)


def oldest_queued_query(db: Db, uid: str):
    """The user's longest-waiting `queued` session (FIFO by `stage_started_at`): the one query the
    start transaction and the hand-off both read."""
    return (
        db.client.collection(c.SESSIONS_COLLECTION)
        .where(filter=FieldFilter("uid", "==", uid))
        .where(filter=FieldFilter("state", "==", c.SESSION_QUEUED))
        .order_by("stage_started_at")
        .limit(1)
    )


def oldest_queued(db: Db, uid: str) -> str | None:
    """The id of the user's longest-waiting `queued` session, if any."""
    docs = list(oldest_queued_query(db, uid).stream())
    return docs[0].id if docs else None


def session_ref(db: Db, uid: str, sid: str):
    """Provide a verified parent reference before accessing its subcollections."""
    return _owned_session(db, uid, sid)[0]


def create_child(
    db: Db, uid: str, sid: str, ref, data: dict[str, Any], *, exclusive: bool
) -> None:
    """Write a subcollection record, optionally rejecting an existing document."""
    operation = create_doc if exclusive else set_doc
    operation(db, ref.path, data, uid)


def create_session(
    db: Db, uid: str, sid: str, session: SessionDoc, status: SessionStatusDoc
) -> None:
    """Atomically insert the private record and its client-readable status mirror."""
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
    """Read the owner's private processing record by ID."""
    return get_doc(db, paths.session(sid), SessionDoc, uid)


def get_status(db: Db, uid: str, sid: str) -> SessionStatusDoc:
    """Read the owner-scoped mirror used to display processing progress."""
    return get_doc(db, paths.document(c.SESSION_STATUS_COLLECTION, sid), SessionStatusDoc, uid)


def update_session(
    db: Db, uid: str, sid: str, fields: dict[str, Any], status: dict[str, Any] | None = None
) -> None:
    """Patch the owned record and any supplied mirror fields in one batch."""
    sref, _ = _owned_session(db, uid, sid)
    now = utcnow()
    batch = db.client.batch()
    batch.update(sref, {**fields, "updated_at": now})
    if status is not None:
        stref = top_ref(db, c.SESSION_STATUS_COLLECTION, sid)
        batch.set(stref, {**status, "uid": uid, "updated_at": now}, merge=True)
    Retry(predicate=if_exception_type(Aborted))(batch.commit)()


def list_sessions(db: Db, uid: str, limit: int = 20, cursor: str | None = None) -> Page[SessionDoc]:
    """Page through an owner's newest records while hiding rows marked for deletion."""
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
    """Remove the private record, its subcollections and the status mirror if present."""
    sref, ssnap = _owned_session(db, uid, sid, missing_ok=True)
    stref, stsnap = _owned_status(db, uid, sid, missing_ok=True)
    if ssnap is not None:
        db.client.recursive_delete(sref)
    if stsnap is not None:
        stref.delete()
    return ssnap is not None or stsnap is not None


def add_recording(db: Db, uid: str, sid: str, rid: str, rec: RecordingDoc) -> None:
    """Write or replace validated media metadata on the owning session."""
    ref = child_ref(db, session_ref(db, uid, sid), c.RECORDINGS_COLLECTION, rid)
    create_child(db, uid, sid, ref, rec.to_store(), exclusive=False)


def list_recordings(db: Db, uid: str, sid: str) -> list[RecordingDoc]:
    """Read media metadata for the owner's session."""
    return query(db, paths.child_collection(sid, c.RECORDINGS_COLLECTION), RecordingDoc, uid).items


def put_transcript(db: Db, uid: str, sid: str, tid: str, transcript: Transcript) -> None:
    """Store transcript data and resolved metadata, removing the blob if the session vanished."""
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
    """Read stored transcript metadata and load its external payload when requested."""
    doc = get_doc(db, paths.child(sid, c.TRANSCRIPTS_COLLECTION, tid), TranscriptDoc, uid)
    if resolve and doc.pointer is not None:
        doc.transcript = Transcript.model_validate(blob_data.unpack(db.blobs, doc.pointer))
    return doc


def get_idempotency(db: Db, uid: str, key: str) -> IdempotencyDoc | None:
    """Find a prior response for the owner and request key, if present."""
    ref = db.client.document(paths.idempotency(uid, key))
    snap = _owned(ref, uid, missing_ok=True)
    return _load(IdempotencyDoc, snap) if snap is not None else None


def put_idempotency(db: Db, uid: str, key: str, doc: IdempotencyDoc) -> bool:
    """Save the replay record once and report whether this caller won the insert race."""
    ref = db.client.document(paths.idempotency(uid, key))
    data = {**doc.to_store(), "uid": uid}
    try:
        Retry(predicate=if_exception_type(Aborted))(ref.create)(data)
        return True
    except AlreadyExists:
        return False


def delete_idempotency(db: Db, uid: str, key: str) -> None:
    """Remove the owner's saved replay record if one exists."""
    if get_idempotency(db, uid, key) is not None:
        db.client.document(paths.idempotency(uid, key)).delete()
