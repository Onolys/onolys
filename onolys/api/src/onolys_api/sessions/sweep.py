"""Bounded recovery for stale sessions and abandoned deletions.

Reads and sweeps share the stale rule; transactions recheck each session so a task
that finishes concurrently wins. Deletions rotate failures to the back.
"""

import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

from google.api_core.exceptions import GoogleAPIError

from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import (
    ASCENDING,
    Db,
    NotFoundError,
    in_transaction,
    owned,
    query_unowned,  # noqa: TID251 — bounded cross-user sweep is deliberately ownerless.
)
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.deletion import delete_session_data
from onolys_api.sessions.models import SessionDoc, SessionError, error_status_fields
from onolys_api.usage.allowance import RefundLog, Usage, log_refund
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    BATCH,
    DELETING_GRACE_S,
    FAILURES,
    LEASE_GRACE_S,
    MAX_ATTEMPTS,
    RETRY_SLACK_S,
    SESSION_FAILED,
    SESSION_UPLOAD_INCOMPLETE,
    STALE_MARGIN_S,
    STALE_STATES,
    TASK_DEADLINE_S,
    TASK_TRANSCRIBE,
    UPLOAD_STATES,
    UPLOAD_URL_TTL_S,
)
from onolys_api.utils.error_codes import ErrorCode


def list_sessions_stuck(db: Db, state: str, before: datetime, limit: int) -> list[SessionDoc]:
    """Find the oldest records in a given state before the cutoff, across owners."""
    return query_unowned(
        db,
        paths.collection(c.SESSIONS_COLLECTION),
        SessionDoc,
        where=(("state", "==", state), ("stage_started_at", "<", before)),
        order=(("stage_started_at", ASCENDING),),
        limit=limit,
    ).items


def _cutoff(s: SessionDoc, now: datetime, settings: Settings) -> datetime:
    """Determine when work becomes stale from its speech recognition or task retry budget."""
    if s.state == c.SESSION_TRANSCRIBING:
        rec = s.steps.get(TASK_TRANSCRIBE)
        limit = (rec.stt_limit_s if rec else None) or settings.stt_time_limit_s
        return now - timedelta(seconds=limit + STALE_MARGIN_S)
    budget = MAX_ATTEMPTS * (TASK_DEADLINE_S + LEASE_GRACE_S) + RETRY_SLACK_S
    return now - timedelta(seconds=budget)


def scan_cutoff(state: str, now: datetime, settings: Settings) -> datetime:
    """The sweep's candidate query: sessions in `state` entered before this MAY be stale (never
    later than the exact per-session cutoff; `settle_if_stale` decides)."""
    if state in UPLOAD_STATES:
        return now - timedelta(seconds=UPLOAD_URL_TTL_S + STALE_MARGIN_S)
    if state == c.SESSION_TRANSCRIBING:  # a recording's own cap is at least the configured minimum
        return now - timedelta(
            seconds=min(settings.stt_cap_min_s, settings.stt_time_limit_s) + STALE_MARGIN_S
        )
    return now - timedelta(seconds=MAX_ATTEMPTS * (TASK_DEADLINE_S + LEASE_GRACE_S) + RETRY_SLACK_S)


def settle_if_stale(db: Db, s: SessionDoc, now: datetime, settings: Settings) -> SessionDoc:
    """`s`, or its fresh copy after trying to fail it because its chain is dead (the transaction
    may find it moved on: a finished task wins)."""
    if s.state in UPLOAD_STATES:
        # non-terminal and free: the user can resume (new URL + complete) or delete it
        cutoff = now - timedelta(seconds=UPLOAD_URL_TTL_S + STALE_MARGIN_S)
        if (s.stage_started_at or s.updated_at) >= cutoff:
            return s
        try:
            fail_stale_session(db, s.uid, s.id, s.state, cutoff, None, to=SESSION_UPLOAD_INCOMPLETE)
        except NotFoundError:
            return s
        return sessions_docs.get_session(db, s.uid, s.id)
    failure = FAILURES.get(s.state)
    if failure is None:
        return s
    cutoff = _cutoff(s, now, settings)
    if (s.stage_started_at or s.updated_at) >= cutoff:
        return s
    step, code = failure, ErrorCode.DEADLINE_EXCEEDED
    try:
        failed = fail_stale_session(db,
            s.uid,
            s.id,
            s.state,
            cutoff,
            SessionError(code=code.code, step=step, kind=code.category),
            fail_runs=s.state == c.SESSION_RUNNING,
        )
    except NotFoundError:
        return s
    if failed:
        log.failed("session_stale", session_id=s.id, step=step, error_code=code,
                    exc="StaleSession")  # fmt: skip
    return sessions_docs.get_session(db, s.uid, s.id)


@dataclass(frozen=True)
class SweepResult:
    """Counts state changes and completed deletions in one recovery pass."""
    settled: int = 0
    deleted: int = 0

    def as_dict(self) -> dict[str, int]:
        """Expose recovery counters as structured log fields."""
        return asdict(self)


def _settle_stale(db: Db, settings: Settings, now: datetime, batch: int) -> int:
    """Check candidate sessions and count state changes up to the batch budget."""
    settled = 0
    for state in STALE_STATES:
        room = batch - settled
        if room <= 0:
            break
        stuck = list_sessions_stuck(
            db, state, scan_cutoff(state, now, settings), room
        )
        for s in stuck:
            try:
                if settle_if_stale(db, s, now, settings).state != s.state:
                    settled += 1
            except Exception as e:  # noqa: BLE001 - one bad session must not stop the pass
                log.emit("sweep_item_failed", logging.WARNING, session_id=s.id, step="settle",
                          exc=e)  # fmt: skip
    return settled


def _back_of_queue(db: Db, s, now: datetime) -> None:
    """A session whose deletion keeps failing would stay first in the oldest-first batch and starve
    every later one: restart its grace period so the next sweeps reach the others first."""
    try:
        sessions_docs.update_session(db, s.uid, s.id, {"stage_started_at": now})
    except NotFoundError:
        pass
    except GoogleAPIError as exc:
        log.emit(
            "sweep_item_failed", logging.WARNING, session_id=s.id, step="defer_delete",
            exc=log.unwrap_exception(exc),
        )


def _resume_deletes(db: Db, blobs: BlobStore, now: datetime, batch: int) -> int:
    """Retry abandoned hard deletions and defer stalled records so later work can proceed."""
    deleted = 0
    cutoff = now - timedelta(seconds=DELETING_GRACE_S)
    for s in list_sessions_stuck(db, c.SESSION_DELETING, cutoff, batch):
        if s.discard_code:
            _back_of_queue(db, s, now)
            continue  # a failed upload's tombstone: the discard task owns its cleanup
        try:
            delete_session_data(db, blobs, s.uid, s.id)
            deleted += 1
        except Exception as e:  # noqa: BLE001 - retried by a later sweep
            log.emit("sweep_item_failed", logging.WARNING, session_id=s.id, step="delete",
                      exc=e)  # fmt: skip
            _back_of_queue(db, s, now)
    return deleted


def run_sweep(
    db: Db, blobs: BlobStore, settings: Settings, now: datetime, batch: int = BATCH
) -> SweepResult:
    """Recover stalled work and resume deletions in bounded batches."""
    result = SweepResult(
        settled=_settle_stale(db, settings, now, batch),
        deleted=_resume_deletes(db, blobs, now, batch),
    )
    log.emit("sweep_done", **result.as_dict())
    return result


def fail_stale_session(
    db: Db,
    uid: str,
    sid: str,
    state: str,
    before: datetime,
    error: SessionError | None,
    to: str = SESSION_FAILED,
    fail_runs: bool = False,
) -> bool:
    """Recheck age and state atomically before settling stuck work, its runs and the charge."""
    sref = db.client.document(paths.session(sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))

    def txn_fn(txn) -> tuple[bool, RefundLog | None]:
        snap = owned(sref, uid, transaction=txn)
        sess = snap.to_dict() or {}
        started = sess.get("stage_started_at") or sess["updated_at"]
        if sess.get("state") != state or started >= before:
            return False, None
        owned(stref, uid, missing_ok=True, transaction=txn)
        now = utcnow()
        # all reads before any write: the runs; `Usage.refund` reads its usage doc, then writes
        runs: list[tuple[Any, dict]] = []
        run_done = False
        if fail_runs:
            for rs in db.client.collection(paths.child_collection(sid, c.RUNS_COLLECTION)).stream(
                transaction=txn
            ):
                rd = rs.to_dict() or {}
                run_done = run_done or rd.get("status") == c.TASK_DONE
                runs.append((rs.reference, rd))
        stored = error
        refund = None
        if to == c.SESSION_FAILED and error is not None:  # a finished run keeps its unit
            usage = Usage.session(db, txn, uid, sref, sess)
            usage.refund(error, refundable=not run_done)
            refund = usage.refund_log
            stored = error.model_copy(update={"counted": usage.counted})
        for rref, rd in runs:
            if rd.get("status") not in (c.TASK_DONE, c.TASK_FAILED):
                txn.update(rref, {
                    "status": c.TASK_FAILED, "ended": now, "error": ErrorCode.RUN_FAILED.code,
                })
        fields: dict[str, Any] = {"state": to, "error": stored.model_dump() if stored else None,
                                  "updated_at": now}  # fmt: skip
        if error and error.step and error.step in (sess.get("steps") or {}):
            fields[f"steps.{error.step}.status"] = c.TASK_FAILED
            fields[f"steps.{error.step}.ended"] = now
            fields[f"steps.{error.step}.error"] = error.code
        txn.update(sref, fields)
        txn.set(
            stref,
            {
                "state": to,
                **error_status_fields(stored),
                "uid": uid,
                "updated_at": now,
            },  # fmt: skip
            merge=True,
        )
        return True, refund

    settled, refund = in_transaction(db, txn_fn)
    log_refund(refund)
    return settled

