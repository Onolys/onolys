"""Session lifecycle transactions and guards shared by HTTP and worker callers.

Delete marks a session before sweeping its blobs. A worker checks after writing:
its earlier writes are swept by delete; later writes are purged by ensure_active.
Cancellation keeps the data and stops further work.
"""

import logging
from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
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
from onolys_api.sessions.models import SessionDoc, SessionError, SessionStatusDoc
from onolys_api.sessions.state import invalid_state
from onolys_api.sessions.sweep import settle_if_stale
from onolys_api.tasks.errors import Cancelled
from onolys_api.usage.allowance import RefundLog, Usage, charge_counted, log_charge, log_refund
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    SESSION_CANCELLED,
    SESSION_DELETING,
    SESSION_FAILED,
    SESSION_RUNNING,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError


class CancelResult(StrEnum):
    """Whether cancellation succeeded or the session has already ended."""

    CANCELLED = "cancelled"
    INVALID = "invalid"


CancelOutcome = tuple[Literal[CancelResult.CANCELLED], bool] | tuple[Literal[CancelResult.INVALID]]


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
    are charged to the current month (`Usage.charge`: cap check, usage increment,
    `charge=held`); over the cap raises 429 `monthly_cap_reached` and nothing is written.

    A plan that writes `failed` also refunds a held charge in this transaction when the failure's
    rule says so (`Usage.refund`), so the state and the refund commit together or not
    at all; the stored error's `counted` says whether the unit stayed spent."""
    sref = db.client.document(paths.session(sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    refs = []
    for rel, data, exclusive in children:
        coll, doc_id = rel.split("/")
        refs.append((db.client.document(paths.child(sid, coll, doc_id)), data, exclusive))

    def txn_fn(txn) -> tuple[SessionDoc | None, bool, RefundLog | None]:
        snap = owned(sref, uid, transaction=txn)
        stsnap = owned(stref, uid, transaction=txn)
        for ref, _, exclusive in refs:
            if exclusive and ref.get(transaction=txn).exists:
                raise ConflictError()
        session = _load(SessionDoc, snap)
        result = plan(session, _load(SessionStatusDoc, stsnap))
        if result is None:
            return None, False, None
        allowance = Usage.session(db, txn, uid, sref, snap.to_dict() or {})
        # The usage reads and writes precede our own first write.
        charged = charge is not None and allowance.charge(session.n_runs, defaults=charge)
        s_fields, st_fields = result
        if s_fields.get("state") == c.SESSION_FAILED and s_fields.get("error"):
            allowance.refund(SessionError.model_validate(s_fields["error"]))
            counted = allowance.counted
            s_fields = {**s_fields, "error": {**s_fields["error"], "counted": counted}}
            st_fields = {**st_fields, "counted": counted}
        now = utcnow()
        write_session_in_transaction(txn, sref, stref, uid, s_fields, st_fields, now)
        for ref, data, _ in refs:
            txn.set(ref, data)
        return session, charged, allowance.refund_log

    try:
        session, charged, refund = in_transaction(db, txn_fn)
    except ApiError as error:
        if charge is not None:
            log_charge(uid, "eval", sid, error=error)
        raise
    if charged:
        log_charge(uid, "eval", sid)
    log_refund(refund)
    return session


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


def cancel_session(db: Db, uid: str, sid: str) -> CancelOutcome:
    """Stop processing atomically. A cancel neither charges nor refunds:
    `counted` reports whether the session holds a charge, and repeat calls answer the same."""
    sref = db.client.document(paths.session(sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    done: dict[str, Any] = {}  # filled by the committing pass; logged after the commit

    def txn_fn(txn) -> CancelOutcome:
        done.clear()
        snap = owned(sref, uid, transaction=txn)
        sess = snap.to_dict() or {}
        state = sess.get("state")
        if state == SESSION_DELETING:
            raise NotFoundError()
        if state == SESSION_CANCELLED:
            return (CancelResult.CANCELLED, bool((sess.get("cancel") or {}).get("counted")))
        if state not in c.CANCELLABLE_STATES:
            return (CancelResult.INVALID,)
        # all reads before any write
        owned(stref, uid, missing_ok=True, transaction=txn)
        run = (
            sessions_docs.read_reserved_run(db, sid, sess.get("first_run_id"), txn)
            if state == SESSION_RUNNING else None
        )
        open_run = run is not None and run.get("status") in (c.TASK_PENDING, c.TASK_RUNNING)
        charge = sess.get("charge") or {}
        held = charge_counted(charge)
        units = charge.get("units", 0) if held else 0
        now = utcnow()
        if open_run:
            txn.update(
                run.reference, {"status": c.TASK_FAILED, "error": SESSION_CANCELLED, "ended": now}
            )
        txn.update(
            sref,
            {"state": SESSION_CANCELLED, "updated_at": now, "stage_started_at": now,
             "cancel": {"counted": held, "units": units, "at": now}},
        )  # fmt: skip
        txn.set(
            stref,
            {
                "state": SESSION_CANCELLED,
                "counted": held,
                "uid": uid,
                "updated_at": now,
                "stage_started_at": now,
                "progress_next": None,
                "stage_expected_s": None,
            },
            merge=True,
        )
        done.update(
            from_state=state, counted=held,
            run_id=run.id if open_run else None,
        )  # fmt: skip
        return (CancelResult.CANCELLED, held)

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
        raise ApiError(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"cursor of {len(cursor or '')} characters matches no session (limit {limit})",
        ) from None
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


def request_cancel(db: Db, uid: str, sid: str) -> bool:
    """Cancel without stale settlement; repeat calls answer the same."""
    session = sessions_docs.get_session(db, uid, sid)
    if session.state == SESSION_DELETING:
        raise NotFoundError()
    log.emit("session_cancel_requested", from_state=session.state)
    try:
        outcome = cancel_session(db, uid, sid)
    except NotFoundError:
        raise
    except Exception as e:
        log.emit("session_cancel_failed", logging.ERROR, exc=e)
        raise
    if outcome[0] is CancelResult.INVALID:
        raise invalid_state()
    return outcome[1]
