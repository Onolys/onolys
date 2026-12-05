"""Bounded recovery for stale sessions, abandoned deletions and leaked run slots.

Reads and sweeps share the stale rule; transactions recheck each session so a task
that finishes concurrently wins. Deletions rotate failures to the back and active
users share a persisted checkpoint across worker instances.
"""

import logging
from collections.abc import Callable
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
from onolys_api.external.firestore.store import uid_query as _uid_query
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.deletion import delete_session_data
from onolys_api.sessions.models import SessionDoc, SessionError, error_status_fields
from onolys_api.tasks.errors import kind_for_code
from onolys_api.usage import charge as usage_charge
from onolys_api.usage.docs import UserDoc
from onolys_api.utils import constants as c
from onolys_api.utils import log, paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    BATCH,
    DELETING_GRACE_S,
    ERROR_DEADLINE_EXCEEDED,
    FAILURES,
    LEASE_GRACE_S,
    MAX_ATTEMPTS,
    RETRY_SLACK_S,
    SESSION_DELETING,
    SESSION_FAILED,
    SESSION_RUNNING,
    SESSION_UPLOAD_INCOMPLETE,
    STALE_MARGIN_S,
    STALE_STATES,
    TASK_DEADLINE_S,
    TASK_TRANSCRIBE,
    UPLOAD_STATES,
    UPLOAD_URL_TTL_S,
)


def active_cursor(data: dict) -> tuple[int, str] | None:
    """An absent or malformed checkpoint restarts the bounded scan safely."""
    count, uid = data.get("active_runs"), data.get("uid")
    if type(count) is int and count > 0 and isinstance(uid, str) and uid and "/" not in uid:
        return count, uid
    return None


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


def list_uids_with_active_runs(db: Db, limit: int) -> list[str]:
    """Rotate a bounded user page, retaining its full sort key after repair or deletion."""
    if limit <= 0:
        return []
    checkpoint = db.client.document(paths.active_scan())

    def txn_fn(txn) -> list[str]:
        cursor = active_cursor(checkpoint.get(transaction=txn).to_dict() or {})
        after = None
        if cursor is not None:
            count, uid = cursor
            after = {
                "active_runs": count,
                "__name__": db.client.document(paths.document(c.USERS_COLLECTION, uid)),
            }
        options = dict(
            where=(("active_runs", ">", 0),),
            order=(
                ("active_runs", ASCENDING),
                ("__name__", ASCENDING),
            ),
            limit=limit,
            projection=("active_runs",),
            transaction=txn,
        )
        page = query_unowned(
            db, paths.collection(c.USERS_COLLECTION), UserDoc, cursor=after, **options
        ).items
        if not page and cursor is not None:
            page = query_unowned(db, paths.collection(c.USERS_COLLECTION), UserDoc, **options).items
        if page:
            last = page[-1]
            txn.set(checkpoint, {"active_runs": last.active_runs, "uid": last.id})
        return [user.id for user in page]

    return in_transaction(db, txn_fn)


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
    step, code = failure, ERROR_DEADLINE_EXCEEDED
    try:
        failed = fail_stale_session(db,
            s.uid,
            s.id,
            s.state,
            cutoff,
            SessionError(code=code, step=step, kind=kind_for_code(code)),
            release_runs=s.state == c.SESSION_RUNNING,
        )
    except NotFoundError:
        return s
    if failed:
        log.failed("session_stale", session_id=s.id, step=step, error_code=code,
                    exc_class="StaleSession")  # fmt: skip
    return sessions_docs.get_session(db, s.uid, s.id)


@dataclass(frozen=True)
class SweepResult:
    """Counts state changes, completed deletions and recovered quota slots in one recovery pass."""
    settled: int = 0
    deleted: int = 0
    repaired: int = 0
    started: int = 0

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
                          exc_class=type(e).__name__)  # fmt: skip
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
            exc_class=log.exception_class(exc),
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
                      exc_class=type(e).__name__)  # fmt: skip
            _back_of_queue(db, s, now)
    return deleted


def _repair_slots(db: Db, uids: list[str]) -> int:
    """Reconcile a bounded page of users and count the quota slots recovered."""
    repaired = 0
    for uid in uids:
        try:
            repaired += reconcile_active_runs(db, uid)
        except Exception as e:  # noqa: BLE001
            log.emit("sweep_item_failed", logging.WARNING, step="repair",
                      exc_class=type(e).__name__)  # fmt: skip
    return repaired


HELD_BEFORE_QUEUE = "concurrent_runs"  # the error code the pre-queue code parked a session with


def list_held_sessions(db: Db, limit: int) -> list[SessionDoc]:
    """The oldest sessions held under the old code: `awaiting_input` with a `concurrent_runs`
    error and no first run (the Start button that released them no longer exists)."""
    held = query_unowned(
        db,
        paths.collection(c.SESSIONS_COLLECTION),
        SessionDoc,
        where=(("state", "==", c.SESSION_AWAITING_INPUT), ("error.code", "==", HELD_BEFORE_QUEUE)),
        order=(("stage_started_at", ASCENDING),),
        limit=limit,
    ).items
    return [s for s in held if not s.first_run_id]


def _start_held(db: Db, start_first_run: Callable[[str, str], None], batch: int) -> int:
    """Start (or queue) sessions held before the run queue existed. A deploy leaves such sessions
    `awaiting_input` with nothing to re-trigger them, so the sweep runs them through the normal
    first-run start, which clears the error. Counts those that are now `running`."""
    started = 0
    for s in list_held_sessions(db, batch):
        try:
            start_first_run(s.uid, s.id)
            started += sessions_docs.get_session(db, s.uid, s.id).state == SESSION_RUNNING
        except Exception as e:  # noqa: BLE001 - one bad session must not stop the pass
            log.emit("sweep_item_failed", logging.WARNING, session_id=s.id, step="start_held",
                      exc_class=type(e).__name__)  # fmt: skip
    return started


def _start_queued(
    db: Db, start_next: Callable[[str], None], now: datetime, batch: int, active: list[str]
) -> int:
    """Backup for a crash or a stale settle that freed a slot without starting the queue: the
    users from the active-runs scan plus the owners of the oldest queued sessions each get
    `start_next`. Counts the queued sessions that left `queued` (it never raises)."""
    waiting = [s.uid for s in list_sessions_stuck(db, c.SESSION_QUEUED, now, batch)]
    started = 0
    for uid in dict.fromkeys([*active, *waiting]):
        head = sessions_docs.oldest_queued(db, uid)
        if head is None:
            continue
        start_next(uid)
        started += sessions_docs.get_session(db, uid, head).state == SESSION_RUNNING
    return started


def run_sweep(
    db: Db, blobs: BlobStore, start_next: Callable[[str], None],
    start_first_run: Callable[[str, str], None], settings: Settings, now: datetime,
    batch: int = BATCH,
) -> SweepResult:
    """Recover stalled work, resume deletions, repair leaked quota slots and start queued (and
    old held) sessions a missed release left waiting, in bounded batches. `start_next(uid)` and
    `start_first_run(uid, sid)` are the pipeline's start hand-offs, injected so the sweep never
    imports the pipeline."""
    settled = _settle_stale(db, settings, now, batch)
    deleted = _resume_deletes(db, blobs, now, batch)
    active = list_uids_with_active_runs(db, batch)
    repaired = _repair_slots(db, active)
    started = _start_held(db, start_first_run, batch)
    started += _start_queued(db, start_next, now, batch, active)
    result = SweepResult(settled=settled, deleted=deleted, repaired=repaired, started=started)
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
    release_runs: bool = False,
) -> bool:
    """Recheck age and state atomically before settling stuck work, run slots and the charge."""
    sref = db.client.document(paths.session(sid))
    stref = db.client.document(paths.document(c.SESSION_STATUS_COLLECTION, sid))
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))

    def txn_fn(txn) -> bool:
        snap = owned(sref, uid, transaction=txn)
        sess = snap.to_dict() or {}
        started = sess.get("stage_started_at") or sess["updated_at"]
        if sess.get("state") != state or started >= before:
            return False
        owned(stref, uid, missing_ok=True, transaction=txn)
        now = utcnow()
        # all reads before any write: the unreleased runs, the user, the charge's usage doc
        runs: list[tuple[Any, dict]] = []
        user: dict[str, Any] = {}
        run_done = False
        if release_runs:
            user = user_ref.get(transaction=txn).to_dict() or {}
            for rs in db.client.collection(paths.child_collection(sid, c.RUNS_COLLECTION)).stream(
                transaction=txn
            ):
                rd = rs.to_dict() or {}
                run_done = run_done or rd.get("status") == c.TASK_DONE
                if not rd.get("released"):
                    runs.append((rs.reference, rd))
        usage_ref, usage = usage_charge.read_failure_charge(db, txn, uid, sess)
        for rref, rd in runs:
            if rd.get("status") not in (c.TASK_DONE, c.TASK_FAILED):
                txn.update(rref, {"status": c.TASK_FAILED, "ended": now, "error": "run_failed"})
            if usage_charge.release_run_in_transaction(txn, rref, rd, user_ref, user):
                user["active_runs"] = max(0, user.get("active_runs", 0) - 1)
        stored = error
        if to == c.SESSION_FAILED and error is not None:  # a finished run keeps its unit
            counted = usage_charge.settle_failure_charge(
                txn, sref, sess, usage_ref, usage, error, refundable=not run_done
            )
            stored = error.model_copy(update={"counted": counted})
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
                **error_status_fields(stored, sess.get("retry_count", 0)),
                "uid": uid,
                "updated_at": now,
            },  # fmt: skip
            merge=True,
        )
        return True

    return in_transaction(db, txn_fn)


def reconcile_active_runs(db: Db, uid: str) -> int:
    """Clear leaked reservations and lower the owner's concurrent counter to match live jobs."""
    user_ref = db.client.document(paths.document(c.USERS_COLLECTION, uid))

    def txn_fn(txn) -> int:
        user = user_ref.get(transaction=txn).to_dict() or {}
        held = user.get("active_runs", 0)
        if held <= 0:
            return 0
        mine = _uid_query(db.client.collection_group(c.RUNS_COLLECTION), uid)
        mine = mine.stream(transaction=txn)
        open_runs = [(rs.reference, rs.to_dict() or {}) for rs in mine]
        open_runs = [(ref, d) for ref, d in open_runs if not d.get("released")]
        states = {}
        for ref, _ in open_runs:
            parent = ref.parent.parent  # sessions/{sid}
            if parent.id not in states:
                states[parent.id] = (parent.get(transaction=txn).to_dict() or {}).get("state")
        live, leaked = 0, []
        for ref, d in open_runs:
            state = states[ref.parent.parent.id]
            if state == SESSION_DELETING or (
                state == SESSION_RUNNING and d.get("status") in (c.TASK_PENDING, c.TASK_RUNNING)
            ):
                live += 1  # a delete in progress releases its own runs
            else:
                leaked.append((ref, d))
        for ref, _ in leaked:
            txn.update(ref, {"released": True})
        if held > live:
            txn.set(user_ref, {"active_runs": live}, merge=True)
        return max(0, held - live)

    return in_transaction(db, txn_fn)
