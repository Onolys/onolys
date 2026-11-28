"""Session lifecycle transactions and guards shared by HTTP and worker callers.

Delete marks a session before sweeping its blobs. A worker checks after writing:
its earlier writes are swept by delete; later writes are purged by ensure_active.
Cancellation keeps the data and stops further work.
"""

import uuid
from collections.abc import Callable
from typing import Any, Literal

from google.api_core.exceptions import NotFound as GoogleNotFound

from onolys_api import constants as c
from onolys_api import logs
from onolys_api.data import blobs as blob_data
from onolys_api.data import paths
from onolys_api.data.models import (
    ReportDoc,
    SessionDoc,
    SessionStatusDoc,
    utcnow,
)
from onolys_api.data.store import Db, in_transaction, owned
from onolys_api.data.store import load as _load
from onolys_api.jobs.worker import Cancelled
from onolys_api.repo.base import (
    CancelOutcome,
    ChildWrite,
    ConflictError,
    NotFoundError,
    Repo,
    SessionPlan,
)
from onolys_api.storage.base import BlobStore
from onolys_api.usage import charge as usage_charge
from onolys_api.usage.limits import LimitDefaults, decide_cancel


def transition_session(
    db: Db, uid: str, sid: str, plan: SessionPlan, children: tuple[ChildWrite, ...] = ()
) -> None:
    sref = db.client.document(paths.session(sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    refs = []
    for rel, data, exclusive in children:
        coll, doc_id = rel.split("/")
        refs.append((db.client.document(paths.child(sid, coll, doc_id)), data, exclusive))

    def txn_fn(txn) -> None:
        snap = owned(sref, uid, transaction=txn)
        stsnap = owned(stref, uid, transaction=txn)
        for ref, _, exclusive in refs:
            if exclusive and ref.get(transaction=txn).exists:
                raise ConflictError()
        result = plan(_load(SessionDoc, snap), _load(SessionStatusDoc, stsnap))
        if result is None:
            return
        s_fields, st_fields = result
        now = utcnow()
        txn.update(sref, {**s_fields, "updated_at": now})
        txn.set(stref, {**st_fields, "uid": uid, "updated_at": now}, merge=True)
        for ref, data, _ in refs:
            txn.set(ref, data)

    in_transaction(db, txn_fn)


def confirm_speaker(
    db: Db, uid: str, sid: str, clinician: str, states: tuple[str, ...]
) -> Literal["written", "same", "conflict"]:
    """Select once in `states`, or accept an identical retry without writing.

    Terminal failure/cancellation/deletion precedes idempotency. All checks and writes
    share a transaction so concurrent selections cannot overwrite the chosen speaker.
    """
    # Read inside the txn only: a plain read can abort.
    sref = db.client.document(paths.document(c.SESSIONS_COLLECTION, sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))

    def txn_fn(txn) -> Literal["written", "same", "conflict"]:
        snap = owned(sref, uid, transaction=txn)
        cur = snap.to_dict() or {}
        if cur.get("state") in ("failed", "cancelled", "deleting"):
            return "conflict"
        if cur.get("speaker_confirmed"):
            return "same" if cur.get("clinician_speaker") == clinician else "conflict"
        if cur.get("state") not in states:
            return "conflict"
        owned(stref, uid, missing_ok=True, transaction=txn)
        now = utcnow()
        txn.update(
            sref,
            {"clinician_speaker": clinician, "speaker_confirmed": True, "updated_at": now},
        )
        txn.set(stref, {"speaker_confirmed": True, "uid": uid, "updated_at": now}, merge=True)
        return "written"

    return in_transaction(db, txn_fn)


def _unreleased_run(db: Db, sid: str, txn):
    """Read the first unreleased run after checking its parent owner in the transaction."""
    runs = db.client.collection(paths.child_collection(sid, c.RUNS_COLLECTION))
    for rs in runs.stream(transaction=txn):
        rd = rs.to_dict() or {}
        if not rd.get("released"):
            return rs.reference, rd
    return None, None


def cancel_session(db: Db, uid: str, sid: str, date: str, defaults: LimitDefaults) -> CancelOutcome:
    sref = db.client.document(paths.session(sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    usage_ref = db.client.document(paths.usage(uid, date))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))
    done: dict[str, Any] = {}  # filled by the committing pass; logged after the commit

    def txn_fn(txn) -> CancelOutcome:
        done.clear()
        snap = owned(sref, uid, transaction=txn)
        sess = snap.to_dict() or {}
        state = sess.get("state")
        if state == "deleting":
            raise NotFoundError()
        if state == "cancelled":
            return ("cancelled", bool((sess.get("cancel") or {}).get("counted")))
        if state not in c.CANCELLABLE_STATES:
            return ("invalid",)
        # all reads before any write
        owned(stref, uid, missing_ok=True, transaction=txn)
        usage = usage_ref.get(transaction=txn).to_dict() or {}
        user = user_ref.get(transaction=txn).to_dict() or {}
        run_ref, run = None, None
        if state == "running":
            run_ref, run = _unreleased_run(db, sid, txn)
        run_day = (run.get("cap_date") or date) if run else None
        run_day_ref = db.client.document(paths.usage(uid, run_day)) if run_day else None
        run_day_doc = {}
        if run_day_ref is not None:
            run_day_doc = (
                usage if run_day == date
                else (run_day_ref.get(transaction=txn).to_dict() or {})
            )  # fmt: skip
        op = ((sess.get("steps") or {}).get("transcribe") or {}).get("stt_operation")
        charge = decide_cancel(
            state, bool(op), run.get("counted", True) if run else None,
            sess.get("interview_id"),
        )  # fmt: skip
        now = utcnow()
        if run is not None and run_ref is not None:
            if run.get("status") != "done":
                txn.update(run_ref, {"status": "failed", "error": "cancelled", "ended": now})
            usage_charge.release_run_in_transaction(
                txn, run_ref, run, user_ref, user, run_day_ref, run_day_doc, False
            )
        if charge.units:
            txn.set(
                usage_ref,
                {"uid": uid, "date": date, "runs": usage.get("runs", 0) + charge.units},
                merge=True,
            )
        txn.update(
            sref,
            {"state": "cancelled", "updated_at": now, "stage_started_at": now,
             "cancel": {"counted": charge.counted, "units": charge.units, "at": now}},
        )  # fmt: skip
        txn.set(
            stref,
            {
                "state": "cancelled",
                "counted": charge.counted,
                "uid": uid,
                "updated_at": now,
                "stage_started_at": now,
                "progress_next": None,
                "stage_expected_s": None,
            },
            merge=True,
        )
        done.update(
            from_state=state, counted=charge.counted,
            run_id=run_ref.id if run_ref is not None else None,
        )  # fmt: skip
        return ("cancelled", charge.counted)

    try:
        outcome = in_transaction(db, txn_fn)
    except GoogleNotFound:
        raise NotFoundError() from None
    if done:  # a real transition, not an idempotent repeat
        logs.emit("session_cancelled", **done)
    return outcome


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
        if sess.get("state") == "deleting":
            raise NotFoundError()
        run_snap = run_ref.get(transaction=txn)
        if sess.get("state") != "running" or not run_snap.exists:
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


def ensure_active(repo: Repo, blobs: BlobStore, uid: str, sid: str) -> None:
    """Raise Cancelled (purging nothing) if the session is cancelled; raise NotFoundError (and
    purge every session prefix) if it is gone or deleting."""
    try:
        state = repo.get_session(uid, sid).state
        if state == "cancelled":
            raise Cancelled()
        if state != "deleting":
            return
    except NotFoundError:
        pass
    blobs.delete_prefix(paths.session_prefix(uid, sid))
    blobs.delete_prefix(paths.upload_prefix(uid, sid))
    raise NotFoundError()
