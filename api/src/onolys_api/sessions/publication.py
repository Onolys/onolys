"""Atomic report publication with unique versions, blob cleanup and run-slot release."""

import uuid
from collections.abc import Callable
from typing import Any

from onolys_api import constants as c
from onolys_api.constants import SESSION_DELETING, SESSION_RUNNING
from onolys_api.data import blobs as blob_data
from onolys_api.data import paths
from onolys_api.data.models import ReportDoc, SessionDoc, SessionStatusDoc, utcnow
from onolys_api.data.store import Db, NotFoundError, in_transaction, owned
from onolys_api.data.store import load as _load
from onolys_api.sessions.lifecycle import SessionPlan
from onolys_api.usage import charge as usage_charge


def _drop_pointer(db: Db, pointer) -> None:
    if pointer is not None:
        db.blobs.delete(pointer.key)


def _report_versions(db: Db, sid: str, txn) -> list[int]:
    """Read report versions after checking their parent owner in the transaction."""
    coll = db.client.collection(paths.child_collection(sid, c.REPORTS_COLLECTION))
    return [(s.to_dict() or {}).get("version", 0) for s in coll.stream(transaction=txn)]


def publish_report(
    db: Db, uid: str, sid: str, run_id: str, doc: ReportDoc, run_fields: dict[str, Any],
    plan_for: Callable[[int], SessionPlan], date: str | None,
) -> ReportDoc | None:  # fmt: skip
    sref = db.client.document(paths.session(sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    rep_ref = db.client.document(paths.child(sid, c.REPORTS_COLLECTION, run_id))
    run_ref = db.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
    owned(sref, uid)
    pointer = blob_data.pack(
        db.blobs,
        paths.report_key(uid, sid, f"{run_id}-{uuid.uuid4().hex[:8]}"),
        doc.report or {},
    )  # a unique key: a duplicate publish must not overwrite a committed report's blob
    stored = doc.model_copy(update={"report": None if pointer else doc.report, "pointer": pointer})

    def txn_fn(txn) -> ReportDoc | None:
        snap = owned(sref, uid, transaction=txn)
        stsnap = owned(stref, uid, transaction=txn)
        sess = snap.to_dict() or {}
        rep_snap = rep_ref.get(transaction=txn)
        if rep_snap.exists:  # already published (redelivery): nothing to write
            return _load(ReportDoc, rep_snap)
        if sess.get("state") == SESSION_DELETING:
            raise NotFoundError()
        run_snap = run_ref.get(transaction=txn)
        if sess.get("state") != SESSION_RUNNING or not run_snap.exists:
            return None  # cancelled / failed under the run: publish nothing
        run = run_snap.to_dict() or {}
        versions = _report_versions(db, sid, txn)
        day_key = run.get("cap_date") or date
        user = user_ref.get(transaction=txn).to_dict() or {}
        day_ref = db.client.document(paths.usage(uid, day_key)) if day_key else None
        day = (day_ref.get(transaction=txn).to_dict() or {}) if day_ref else {}
        version = max(versions, default=0) + 1
        s_fields, st_fields = plan_for(version)(
            _load(SessionDoc, snap), _load(SessionStatusDoc, stsnap)
        )
        now = utcnow()
        final = stored.model_copy(update={"version": version})
        txn.set(rep_ref, final.to_store())
        usage_charge.release_run_in_transaction(
            txn, run_ref, run, user_ref, user, day_ref, day, False
        )
        txn.update(run_ref, run_fields)
        txn.update(sref, {**s_fields, "updated_at": now})
        txn.set(stref, {**st_fields, "uid": uid, "updated_at": now}, merge=True)
        return final.model_copy(update={"id": run_id})

    try:
        out = in_transaction(db, txn_fn)
    except NotFoundError:
        _drop_pointer(db, pointer)
        raise
    if out is None or out.pointer != pointer:
        _drop_pointer(db, pointer)  # not published (or someone else's report won)
    return out
