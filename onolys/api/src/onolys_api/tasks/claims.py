"""Lease and attempt rules for task step and run records."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from google.cloud.firestore_v1 import DocumentSnapshot, Transaction

from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, owned
from onolys_api.tasks.errors import Cancelled, Superseded
from onolys_api.utils import constants as c
from onolys_api.utils import paths

ClaimOutcome = Literal["claimed", "done", "failed", "busy"]


@dataclass(frozen=True)
class Claim:
    """Result of claiming a step/run record: `claimed` (caller owns it now, `attempts` counts
    claims), `done`/`failed` (terminal: a duplicate delivery), `busy` (running inside its lease)."""

    outcome: ClaimOutcome
    attempts: int = 0


def decide_claim(
    status: str | None, started: datetime | None, attempts: int, now: datetime, lease_s: float
) -> Claim:
    """Shared claim rule. A `running` record older than the lease is re-claimable."""
    if status in (c.TASK_DONE, c.TASK_FAILED):
        return Claim(status, attempts)  # type: ignore[arg-type]
    if (
        status == c.TASK_RUNNING and started is not None
        and now < started + timedelta(seconds=lease_s)
    ):
        return Claim("busy", attempts)
    return Claim("claimed", attempts + 1)


def claim_step(db: Db, uid: str, sid: str, step: str, now: datetime, lease_s: float) -> Claim:
    ref = db.client.document(paths.session(sid))
    owned(ref, uid)

    def txn_fn(txn) -> Claim:
        snap = ref.get(transaction=txn)
        if not snap.exists or (snap.to_dict() or {}).get("uid") != uid:
            raise NotFoundError()
        rec = ((snap.to_dict() or {}).get("steps") or {}).get(step) or {}
        claim = decide_claim(
            rec.get("status"), rec.get("started"), rec.get("attempts", 0), now, lease_s
        )
        if claim.outcome == "claimed":
            txn.update(
                ref,
                {
                    f"steps.{step}.status": c.TASK_RUNNING,
                    f"steps.{step}.attempts": claim.attempts,
                    f"steps.{step}.started": now,
                    f"steps.{step}.error": None,
                },
            )
        return claim

    return in_transaction(db, txn_fn)


def _owned_run(db: Db, uid: str, sid: str, run_id: str, txn: Transaction):
    session = owned(db.client.document(paths.session(sid)), uid, transaction=txn)
    if session.get("state") == c.SESSION_DELETING:
        raise NotFoundError()
    run_ref = db.client.document(paths.child(sid, c.RUNS_COLLECTION, run_id))
    run = owned(run_ref, uid, transaction=txn)
    return session, run


def claim_run(db: Db, uid: str, sid: str, run_id: str, now: datetime, lease_s: float) -> Claim:
    def txn_fn(txn) -> Claim:
        session, run = _owned_run(db, uid, sid, run_id, txn)
        d = run.to_dict() or {}
        claim = decide_claim(d.get("status"), d.get("started"), d.get("attempts", 0), now, lease_s)
        if claim.outcome in ("claimed", "busy"):
            _require_active_run(session, run)
        if claim.outcome == "claimed":
            txn.update(
                run.reference,
                {
                    "status": c.TASK_RUNNING,
                    "attempts": claim.attempts,
                    "started": now,
                    "error": None,
                },
            )
        return claim

    return in_transaction(db, txn_fn)


def _require_active_run(session: DocumentSnapshot, run: DocumentSnapshot) -> None:
    state = session.get("state")
    if state == c.SESSION_CANCELLED:
        raise Cancelled()
    if state != c.SESSION_RUNNING or (run.to_dict() or {}).get("released"):
        raise Superseded()


@dataclass(frozen=True)
class RunAttempt:
    db: Db
    uid: str
    sid: str
    run_id: str
    number: int

    def commit[T](
        self, effect: Callable[[Transaction, DocumentSnapshot, DocumentSnapshot], T],
    ) -> T:
        """Check the claim and apply its effect in one transaction."""
        return in_transaction(self.db, lambda txn: self._apply(txn, effect))

    def _apply(self, txn, effect):
        session, run = _owned_run(self.db, self.uid, self.sid, self.run_id, txn)
        if run.get("attempts") != self.number:
            raise Superseded()
        _require_active_run(session, run)
        if run.get("status") != c.TASK_RUNNING:
            raise Superseded()
        return effect(txn, session, run)

    def update(self, **fields) -> None:
        self.commit(lambda txn, _session, run: txn.update(run.reference, fields))
