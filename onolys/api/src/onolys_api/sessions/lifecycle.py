"""Session lifecycle transactions and guards shared by HTTP and worker callers.

Delete marks a session before sweeping its blobs. A worker checks after writing:
its earlier writes are swept by delete; later writes are purged by ensure_active.
Cancellation keeps the data and stops further work.
"""

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

from google.api_core.exceptions import NotFound as GoogleNotFound

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import (
    ConflictError,
    Db,
    NotFoundError,
    Page,
    in_transaction,
    owned,
)
from onolys_api.external.firestore.store import load as _load
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionDoc, SessionStatusDoc
from onolys_api.sessions.state import invalid_state
from onolys_api.sessions.sweep import settle_if_stale
from onolys_api.tasks.errors import Cancelled
from onolys_api.usage import charge as usage_charge
from onolys_api.usage.limits import LimitDefaults, decide_cancel, utc_date, utc_month
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    SESSION_CANCELLED,
    SESSION_DELETING,
    SESSION_FAILED,
    SESSION_RUNNING,
)
from onolys_api.utils.errors import ApiError

CancelOutcome = tuple[Literal["cancelled"], bool] | tuple[Literal["invalid"]]


ChildWrite = tuple[str, dict[str, Any], bool]


SessionPlan = Callable[[SessionDoc, SessionStatusDoc], tuple[dict[str, Any], dict[str, Any]] | None]


def write_session_in_transaction(txn, sref, stref, uid, fields, status_fields, now) -> None:
    """Write a session and its owned status mirror after the transaction's reads."""
    txn.update(sref, {**fields, "updated_at": now})
    txn.set(stref, {**status_fields, "uid": uid, "updated_at": now}, merge=True)


def transition_session(
    db: Db, uid: str, sid: str, plan: SessionPlan, children: tuple[ChildWrite, ...] = (),
    charge: LimitDefaults | None = None,
) -> SessionDoc | None:
    """Apply the plan and return the prior session from the transaction that committed it.

    `charge` (the configured defaults): a submit. In the same transaction the session's `n_runs`
    are charged to the current month (`charge_in_transaction`: cap check, usage increment,
    `charge=held`); over the cap raises 429 `monthly_cap_reached` and nothing is written."""
    sref = db.client.document(paths.session(sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    month = utc_month()
    refs = []
    for rel, data, exclusive in children:
        coll, doc_id = rel.split("/")
        refs.append((db.client.document(paths.child(sid, coll, doc_id)), data, exclusive))

    def txn_fn(txn) -> SessionDoc | None:
        snap = owned(sref, uid, transaction=txn)
        stsnap = owned(stref, uid, transaction=txn)
        for ref, _, exclusive in refs:
            if exclusive and ref.get(transaction=txn).exists:
                raise ConflictError()
        session = _load(SessionDoc, snap)
        if charge is not None:  # every read precedes the first write
            user = db.client.document(paths.document(c.USERS_COLLECTION, uid)).get(
                transaction=txn
            ).to_dict() or {}
            usage_ref, usage = usage_charge.read_charge_usage(db, txn, uid, month)
        result = plan(session, _load(SessionStatusDoc, stsnap))
        if result is None:
            return None
        if charge is not None:
            usage_charge.charge_in_transaction(
                txn, sref, snap.to_dict() or {}, usage_ref, usage, user, uid, month,
                session.n_runs, charge,
            )
        s_fields, st_fields = result
        now = utcnow()
        write_session_in_transaction(txn, sref, stref, uid, s_fields, st_fields, now)
        for ref, data, _ in refs:
            txn.set(ref, data)
        return session

    return in_transaction(db, txn_fn)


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
        if cur.get("state") in (SESSION_FAILED, SESSION_CANCELLED, SESSION_DELETING):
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
    """Stop processing and settle usage atomically, preserving the charge on repeat calls."""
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
        if state == SESSION_DELETING:
            raise NotFoundError()
        if state == SESSION_CANCELLED:
            return ("cancelled", bool((sess.get("cancel") or {}).get("counted")))
        if state not in c.CANCELLABLE_STATES:
            return ("invalid",)
        # all reads before any write
        owned(stref, uid, missing_ok=True, transaction=txn)
        usage = usage_ref.get(transaction=txn).to_dict() or {}
        user = user_ref.get(transaction=txn).to_dict() or {}
        run_ref, run = None, None
        if state == SESSION_RUNNING:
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
            {"state": SESSION_CANCELLED, "updated_at": now, "stage_started_at": now,
             "cancel": {"counted": charge.counted, "units": charge.units, "at": now}},
        )  # fmt: skip
        txn.set(
            stref,
            {
                "state": SESSION_CANCELLED,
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
        log.emit("session_cancelled", **done)
    return outcome


def owned_open(db: Db, uid: str, sid: str) -> SessionDoc:
    """Read an owned session, hiding sessions marked for deletion."""
    session = sessions_docs.get_session(db, uid, sid)
    if session.state == SESSION_DELETING:
        raise NotFoundError()
    return session


def ensure_active(db: Db, blobs: BlobStore, uid: str, sid: str) -> None:
    """Raise Cancelled (purging nothing) if the session is cancelled; raise NotFoundError (and
    purge every session prefix) if it is gone or deleting."""
    try:
        state = sessions_docs.get_session(db, uid, sid).state
        if state == SESSION_CANCELLED:
            raise Cancelled()
        if state != SESSION_DELETING:
            return
    except NotFoundError:
        pass
    blobs.delete_prefix(paths.session_prefix(uid, sid))
    blobs.delete_prefix(paths.upload_prefix(uid, sid))
    raise NotFoundError()


def list_sessions(
    db: Db, uid: str, settings: Settings, clock: Callable[[], datetime],
    limit: int = 20, cursor: str | None = None,
) -> Page[SessionDoc]:
    """Read a page and settle stalled work, hiding sessions deleted during the read."""
    try:
        page = sessions_docs.list_sessions(db, uid, limit=limit, cursor=cursor)
    except NotFoundError:
        raise ApiError.of(422, "invalid_parameters", "cursor: invalid cursor") from None
    now = clock()
    sessions = [settle_if_stale(db, s, now, settings) for s in page.items]
    visible = [s for s in sessions if s.state != SESSION_DELETING]
    return Page(items=visible, next_cursor=page.next_cursor)


def get_session(
    db: Db, uid: str, sid: str, settings: Settings, clock: Callable[[], datetime],
) -> tuple[SessionDoc, SessionStatusDoc]:
    """Settle a stalled session before returning it and its status mirror."""
    session = settle_if_stale(db, sessions_docs.get_session(db, uid, sid), clock(), settings)
    if session.state == SESSION_DELETING:
        raise NotFoundError()
    return session, sessions_docs.get_status(db, uid, sid)


def request_cancel(
    db: Db, uid: str, sid: str, settings: Settings, clock: Callable[[], datetime],
) -> bool:
    """Cancel without stale settlement; repeat calls preserve the committed charge."""
    session = sessions_docs.get_session(db, uid, sid)
    if session.state == SESSION_DELETING:
        raise NotFoundError()
    defaults = LimitDefaults.from_settings(settings)
    log.emit("session_cancel_requested", from_state=session.state)
    try:
        outcome = cancel_session(db, uid, sid, utc_date(clock()), defaults)
    except NotFoundError:
        raise
    except Exception as e:
        log.emit("session_cancel_failed", logging.ERROR, exc_class=type(e).__name__)
        raise
    if outcome[0] == "invalid":
        raise invalid_state()
    return outcome[1]
