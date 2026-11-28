"""Bounded recovery for stale sessions, abandoned deletions and leaked run slots.

Reads and sweeps share the stale rule; transactions recheck each session so a task
that finishes concurrently wins. Deletions rotate failures to the back and active
users share a persisted checkpoint across worker instances.
"""

import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

from google.cloud import firestore

from onolys_api import constants as c
from onolys_api import logs
from onolys_api.adapters.error_map import kind_for_code
from onolys_api.config import Settings
from onolys_api.constants import (
    BATCH,
    DEADLINE_S,
    DELETING_GRACE_S,
    FAILURES,
    LEASE_GRACE_S,
    LOST_TASK_CODE,
    MAX_ATTEMPTS,
    RETRY_SLACK_S,
    STALE_MARGIN_S,
    STALE_STATES,
    STEP,
    UPLOAD_INCOMPLETE,
    UPLOAD_STATES,
    UPLOAD_URL_TTL_S,
)
from onolys_api.data import paths
from onolys_api.data.models import SessionDoc, SessionError, UserDoc
from onolys_api.data.store import Db, in_transaction, query_unowned
from onolys_api.jobs.delete import delete_session_data
from onolys_api.repo.base import NotFoundError, Repo
from onolys_api.storage.base import BlobStore


def _cutoff(s: SessionDoc, now: datetime, settings: Settings) -> datetime:
    if s.state == c.SESSION_TRANSCRIBING:
        rec = s.steps.get(STEP)
        limit = (rec.stt_limit_s if rec else None) or settings.stt_time_limit_s
        return now - timedelta(seconds=limit + STALE_MARGIN_S)
    budget = MAX_ATTEMPTS * (DEADLINE_S + LEASE_GRACE_S) + RETRY_SLACK_S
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
    return now - timedelta(seconds=MAX_ATTEMPTS * (DEADLINE_S + LEASE_GRACE_S) + RETRY_SLACK_S)


def settle_if_stale(repo: Repo, s: SessionDoc, now: datetime, settings: Settings) -> SessionDoc:
    """`s`, or its fresh copy after trying to fail it because its chain is dead (the transaction
    may find it moved on: a finished task wins)."""
    if s.state in UPLOAD_STATES:
        # non-terminal and free: the user can resume (new URL + complete) or delete it
        cutoff = now - timedelta(seconds=UPLOAD_URL_TTL_S + STALE_MARGIN_S)
        if (s.stage_started_at or s.updated_at) >= cutoff:
            return s
        try:
            repo.fail_stale_session(s.uid, s.id, s.state, cutoff, None, to=UPLOAD_INCOMPLETE)
        except NotFoundError:
            return s
        return repo.get_session(s.uid, s.id)
    failure = FAILURES.get(s.state)
    if failure is None:
        return s
    cutoff = _cutoff(s, now, settings)
    if (s.stage_started_at or s.updated_at) >= cutoff:
        return s
    step, code = failure, LOST_TASK_CODE
    try:
        failed = repo.fail_stale_session(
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
        logs.failed("session_stale", session_id=s.id, step=step, error_code=code,
                    exc_class="StaleSession")  # fmt: skip
    return repo.get_session(s.uid, s.id)


def active_cursor(data: dict) -> tuple[int, str] | None:
    """An absent or legacy/malformed checkpoint restarts the bounded scan safely."""
    count, uid = data.get("active_runs"), data.get("uid")
    if type(count) is int and count > 0 and isinstance(uid, str) and uid and "/" not in uid:
        return count, uid
    return None


def list_sessions_stuck(db: Db, state: str, before: datetime, limit: int) -> list[SessionDoc]:
    return query_unowned(
        db,
        paths.collection(c.SESSIONS_COLLECTION),
        SessionDoc,
        where=(("state", "==", state), ("stage_started_at", "<", before)),
        order=(("stage_started_at", firestore.Query.ASCENDING),),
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
                ("active_runs", firestore.Query.ASCENDING),
                ("__name__", firestore.Query.ASCENDING),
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


@dataclass(frozen=True)
class SweepResult:
    settled: int = 0
    deleted: int = 0
    repaired: int = 0

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


def _settle_stale(repo: Repo, settings: Settings, now: datetime, batch: int) -> int:
    settled = 0
    for state in STALE_STATES:
        room = batch - settled
        if room <= 0:
            break
        for s in repo.list_sessions_stuck(state, scan_cutoff(state, now, settings), room):
            try:
                if settle_if_stale(repo, s, now, settings).state != s.state:
                    settled += 1
            except Exception as e:  # noqa: BLE001 - one bad session must not stop the pass
                logs.emit("sweep_item_failed", logging.WARNING, session_id=s.id, step="settle",
                          exc_class=type(e).__name__)  # fmt: skip
    return settled


def _back_of_queue(repo: Repo, s, now: datetime) -> None:
    """A session whose deletion keeps failing would stay first in the oldest-first batch and starve
    every later one: restart its grace period so the next sweeps reach the others first."""
    try:
        repo.update_session(s.uid, s.id, {"stage_started_at": now})
    except Exception:  # noqa: BLE001 - best effort; the session may be gone already
        pass


def _resume_deletes(repo: Repo, blobs: BlobStore, now: datetime, batch: int) -> int:
    deleted = 0
    cutoff = now - timedelta(seconds=DELETING_GRACE_S)
    for s in repo.list_sessions_stuck(c.SESSION_DELETING, cutoff, batch):
        if s.discard_code:
            _back_of_queue(repo, s, now)
            continue  # a failed upload's tombstone: the discard task owns its cleanup
        try:
            delete_session_data(repo, blobs, s.uid, s.id)
            deleted += 1
        except Exception as e:  # noqa: BLE001 - retried by a later sweep
            logs.emit("sweep_item_failed", logging.WARNING, session_id=s.id, step="delete",
                      exc_class=type(e).__name__)  # fmt: skip
            _back_of_queue(repo, s, now)
    return deleted


def _repair_slots(repo: Repo, batch: int) -> int:
    repaired = 0
    for uid in repo.list_uids_with_active_runs(batch):
        try:
            repaired += repo.reconcile_active_runs(uid)
        except Exception as e:  # noqa: BLE001
            logs.emit("sweep_item_failed", logging.WARNING, step="repair",
                      exc_class=type(e).__name__)  # fmt: skip
    return repaired


def run_sweep(
    repo: Repo, blobs: BlobStore, settings: Settings, now: datetime, batch: int = BATCH
) -> SweepResult:
    result = SweepResult(
        settled=_settle_stale(repo, settings, now, batch),
        deleted=_resume_deletes(repo, blobs, now, batch),
        repaired=_repair_slots(repo, batch),
    )
    logs.emit("sweep_done", **result.as_dict())
    return result
