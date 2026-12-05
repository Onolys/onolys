"""Publish a report, its run artifacts, and the completed run in one transaction."""

import logging
import uuid
from collections.abc import Callable
from typing import Any

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import Db, NotFoundError, load, owned
from onolys_api.external.gcs import blobs as blob_data
from onolys_api.reports.docs import ReportDoc
from onolys_api.sessions.lifecycle import SessionPlan, write_session_in_transaction
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.tasks.errors import Cancelled, Superseded
from onolys_api.tasks.runner import RunAttempt
from onolys_api.usage import charge as usage_charge
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths


def _report_versions(db: Db, sid: str, txn) -> list[int]:
    """Read report versions after checking their parent owner in the transaction."""
    coll = db.client.collection(paths.child_collection(sid, c.REPORTS_COLLECTION))
    return [(s.to_dict() or {}).get("version", 0) for s in coll.stream(transaction=txn)]


def publish_report(
    attempt: RunAttempt, doc: ReportDoc, run_fields: dict[str, Any],
    plan_for: Callable[[int], SessionPlan], *, artifacts: dict[str, bytes] | None = None,
) -> ReportDoc:  # fmt: skip
    """Publish a versioned result under the run claim and release the quota slot."""
    db, uid, sid, run_id = attempt.db, attempt.uid, attempt.sid, attempt.run_id
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    rep_ref = db.client.document(paths.child(sid, c.REPORTS_COLLECTION, run_id))
    candidate = uuid.uuid4().hex
    prefix = paths.run_attempt_prefix(uid, sid, run_id, attempt.number, candidate)
    report_key = paths.report_key(uid, sid, f"{run_id}-{candidate}")

    try:
        for name, data in (artifacts or {}).items():
            db.blobs.put_bytes(paths.artifact_key(prefix, name), data, "application/json")
        pointer = blob_data.pack(db.blobs, report_key, doc.report or {})
    except Exception:
        # A blob upload can have stored the data before raising.
        _discard_candidates(db, prefix, lambda: db.blobs.delete(report_key))
        raise
    stored = doc.model_copy(update={"report": None if pointer else doc.report, "pointer": pointer})

    def publish(txn, session, run_snap) -> ReportDoc:
        status = owned(stref, uid, transaction=txn)
        run = run_snap.to_dict() or {}
        version = max(_report_versions(db, sid, txn), default=0) + 1
        user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
        user = user_ref.get(transaction=txn).to_dict() or {}
        fields, status_fields = plan_for(version)(
            load(SessionDoc, session), load(SessionStatusDoc, status),
        )
        now = utcnow()
        final = stored.model_copy(update={"id": run_id, "version": version})
        txn.create(rep_ref, final.to_store())
        usage_charge.release_run_in_transaction(txn, run_snap.reference, run, user_ref, user)
        txn.update(run_snap.reference, {
            **run_fields,
            "status": c.TASK_DONE,
            "ended": now,
            "error": None,
            "artifacts_prefix": db.blobs.uri(prefix),
        })
        write_session_in_transaction(txn, session.reference, stref, uid, fields, status_fields, now)
        return final

    try:
        return attempt.commit(publish)
    except (NotFoundError, Cancelled, Superseded):
        _discard_candidates(db, prefix, lambda: blob_data.drop(db.blobs, pointer))
        raise
    # If the commit result is unknown, the candidate may already be live.


def _discard_candidates(db: Db, prefix: str, discard_report: Callable[[], object]) -> None:
    """Best-effort cleanup of this publication's private keys."""
    for discard in (discard_report, lambda: db.blobs.delete_prefix(prefix)):
        try:
            discard()
        except Exception as exc:
            log.emit("run_blob_cleanup_failed", logging.WARNING, exc_class=type(exc).__name__)
