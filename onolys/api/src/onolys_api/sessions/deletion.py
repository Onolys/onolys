"""Hard delete and its cleanup task.

`delete_session_data` is the one routine, run inline by `DELETE /sessions/{id}` and again by the
`delete` task when the inline attempt failed. Every step is safe to repeat:

1. mark the session `deleting` (blocks reads and new runs; a no-op when already marked);
2. release the cap slot of every run that still holds one (queued or running), exactly once, via
   the run's `released` flag. The run task never releases a slot for a session that no longer
   exists, so this is the single owner. Usage counters (`usage/*`, `users/*`) are per user and
   stay;
3. list-and-delete every object under `{uid}/{sid}/` and `uploads/{uid}/{sid}/`, then verify both
   prefixes are empty (else raise: the session stays `deleting`);
4. recursive delete of the session doc, its subcollections and `session_status/{sid}`;
5. one content-free `session_deleted` log line, only by the call that removed the document, so
   retries and duplicate tasks never add a second line. No tombstone is kept.

An in-flight validate or run task that writes blobs after the delete is covered by
`sessions.lifecycle.ensure_active` (it removes what it wrote and answers `gone`).
"""

import logging
from collections.abc import Callable
from datetime import datetime

from onolys_api.external.cloud_tasks.queue import TaskPayload, TaskQueue
from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import (
    ConflictError,
    Db,
    NotFoundError,
    in_transaction,
    owned,
)
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import upload_failed_stub
from onolys_api.sessions.state import advance
from onolys_api.tasks.errors import RetryableError, TaskError
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.runner import TaskContext
from onolys_api.usage.charge import (
    read_failure_charge,
    refund_in_transaction,
    release_run_slot,
)
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths
from onolys_api.utils.constants import SESSION_CANCELLED, SESSION_DELETING
from onolys_api.utils.errors import ApiError


class DeleteIncomplete(Exception):
    """Objects were still listed after the delete (or storage/Firestore raised)."""


def session_prefixes(uid: str, sid: str) -> tuple[str, str]:
    """Locate permanent objects and staged uploads for the same owner's recording."""
    return paths.session_prefix(uid, sid), paths.upload_prefix(uid, sid)


def _release_run_slots(db: Db, uid: str, sid: str) -> None:
    """Release the `active_runs` slot of unfinished jobs. A delete never refunds usage."""
    for run in run_docs.list_runs(db, uid, sid):
        if run.released or run.status not in ("pending", "running"):
            continue  # finished runs already gave their slot back
        try:
            release_run_slot(db, uid, sid, run.run_id)
        except NotFoundError:  # session deleted under the run: the delete already freed the slot
            pass


def delete_session_data(
    db: Db, blobs: BlobStore, uid: str, sid: str, request_id: str | None = None
) -> bool:
    """Delete everything of one session. True when this call removed the session document."""
    try:
        session = sessions_docs.get_session(db, uid, sid)
    except NotFoundError:
        session = None  # an earlier attempt already removed it: only storage may be left
    if session is not None:
        if session.state != SESSION_DELETING:
            advance(db, uid, sid, to=SESSION_DELETING)
        _release_run_slots(db, uid, sid)

    prefixes = session_prefixes(uid, sid)
    for prefix in prefixes:
        blobs.delete_prefix(prefix)
    if any(blobs.list_keys(prefix) for prefix in prefixes):
        raise DeleteIncomplete()

    removed = sessions_docs.delete_session(db, uid, sid)
    if removed:
        log.emit(
            "session_deleted", session_id=sid, uid_hash=log.uid_hash(uid), request_id=request_id
        )
    return removed


def make_delete_handler(blobs: BlobStore) -> Handler:
    """Register with `HandlerSpec(fn, claim=False)`: no step record, the session may be gone."""

    def delete(ctx: TaskContext) -> None:
        try:
            delete_session_data(ctx.db, blobs, ctx.uid, ctx.sid, ctx.request_id)
        except TaskError:
            raise
        except Exception as e:
            log.emit(
                "session_delete_failed", logging.WARNING, session_id=ctx.sid,
                exc_class=type(e).__name__, request_id=ctx.request_id,
            )  # fmt: skip
            raise RetryableError("upstream_unavailable") from None

    return delete


def discard_upload_data(db: Db, blobs: BlobStore, uid: str, sid: str, code: str) -> None:
    """Discard a rejected upload, purging audio only after the tombstone wins a cancel race."""
    discard_failed_upload(db, uid, sid, code)
    blobs.delete_prefix(paths.upload_prefix(uid, sid))
    blobs.delete_prefix(paths.audio_prefix(uid, sid))


def discard_failed_upload(db: Db, uid: str, sid: str, code: str) -> None:
    """Remove private records for a rejected file, leaving a short-lived failure status. A `held`
    charge is refunded in the same transaction as the tombstone; a redelivery returns early."""
    sref = db.client.document(paths.session(sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))

    def txn_fn(txn) -> None:
        sess = owned(sref, uid, transaction=txn).to_dict() or {}
        if sess.get("state") == SESSION_DELETING:
            if sess.get("discard_code") is None:
                raise NotFoundError()  # the Delete path owns it
            return  # our own tombstone from an earlier attempt: resume the cleanup
        if sess.get("state") == SESSION_CANCELLED:
            raise ConflictError()  # cancel deletes nothing
        owned(stref, uid, missing_ok=True, transaction=txn)
        iid = sess.get("interview_id")
        iref = db.client.document(paths.document(c.INTERVIEWS_COLLECTION, iid)) if iid else None
        iv = (iref.get(transaction=txn).to_dict() or {}) if iref is not None else {}
        usage_ref, usage = read_failure_charge(db, txn, uid, sess)  # reads before any write
        now = utcnow()
        refund_in_transaction(txn, sref, sess, usage_ref, usage)  # a rejected file costs nothing
        stub = upload_failed_stub(uid, code, now)
        txn.set(stref, stub.to_store())  # overwrite: no leftover fields
        # the exclusive tombstone: `deleting` is terminal (cancel -> 404, advance -> 409)
        txn.update(sref, {"state": SESSION_DELETING, "discard_code": code, "updated_at": now})
        if iref is not None and iv.get("uid") == uid and iv.get("session_id") == sid:
            state = "ended" if iv.get("state") == "uploaded" else iv.get("state")
            txn.update(iref, {"session_id": None, "state": state})  # the unit links again

    in_transaction(db, txn_fn)
    snap = sref.get()  # cleanup only while OUR tombstone is still there
    data = snap.to_dict() or {}
    if snap.exists and data.get("state") == SESSION_DELETING and data.get("discard_code") == code:
        db.client.recursive_delete(sref)  # doc + recordings, runs, ...


def request_delete(
    db: Db, blobs: BlobStore, uid: str, sid: str, queue: TaskQueue,
    clock: Callable[[], datetime], request_id: str | None = None,
) -> None:
    """Delete now, scheduling another cleanup attempt if storage or documents fail."""
    session = sessions_docs.get_session(db, uid, sid)
    if session.state != SESSION_DELETING:
        advance(db, uid, sid, to=SESSION_DELETING)
    try:
        delete_session_data(db, blobs, uid, sid, request_id)
    except Exception as e:
        log.emit(
            "session_delete_failed", logging.ERROR, session_id=sid,
            exc_class=type(e).__name__, request_id=request_id,
        )
        try:
            # A unique attempt name keeps Cloud Tasks from dropping a repeated cleanup.
            at = int(clock().timestamp())
            queue.enqueue(TaskPayload(kind="delete", uid=uid, sid=sid,
                                      request_id=request_id, n=at))
        except Exception as qe:
            log.emit(
                "delete_enqueue_failed", logging.ERROR, session_id=sid,
                exc_class=type(qe).__name__, request_id=request_id,
            )
        raise ApiError.of(
            503, "upstream_unavailable", "Deletion is in progress; it will finish shortly."
        ) from None
