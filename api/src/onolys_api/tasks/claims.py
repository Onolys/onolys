"""Lease and attempt rules for task step and run records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from onolys_api.constants import RUNS_COLLECTION
from onolys_api.data import paths
from onolys_api.data.store import Db, in_transaction, owned
from onolys_api.repo.base import NotFoundError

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
    if status in ("done", "failed"):
        return Claim(status, attempts)  # type: ignore[arg-type]
    if status == "running" and started is not None and now < started + timedelta(seconds=lease_s):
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
                    f"steps.{step}.status": "running",
                    f"steps.{step}.attempts": claim.attempts,
                    f"steps.{step}.started": now,
                    f"steps.{step}.error": None,
                },
            )
        return claim

    return in_transaction(db, txn_fn)


def claim_run(db: Db, uid: str, sid: str, run_id: str, now: datetime, lease_s: float) -> Claim:
    owned(db.client.document(paths.session(sid)), uid)
    ref = db.client.document(paths.child(sid, RUNS_COLLECTION, run_id))

    def txn_fn(txn) -> Claim:
        snap = ref.get(transaction=txn)
        if not snap.exists:
            raise NotFoundError()
        d = snap.to_dict() or {}
        claim = decide_claim(d.get("status"), d.get("started"), d.get("attempts", 0), now, lease_s)
        if claim.outcome == "claimed":
            txn.update(
                ref,
                {
                    "status": "running",
                    "attempts": claim.attempts,
                    "started": now,
                    "error": None,
                },
            )
        return claim

    return in_transaction(db, txn_fn)
