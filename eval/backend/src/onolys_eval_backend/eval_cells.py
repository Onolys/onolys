"""Immutable cell plans and fenced worker claims in eval-owned documents."""

from datetime import UTC, datetime
from typing import Any, Literal

from onolys_api.data.blobs import unpack
from onolys_api.data.models import BlobPointer, Doc
from onolys_api.data.store import (
    Db,
    NotFoundError,
    get_unowned_doc,
    in_transaction,
    query_unowned,
)
from onolys_engine import Route
from onolys_eval.constants import EVALUATION_IDS
from pydantic import BaseModel, Field

from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES,
    CELL_MAX_ATTEMPTS,
    CELLS_COLLECTION,
    REPORT_PREFIX,
    RUNS_COLLECTION,
    SESSIONS_COLLECTION,
    TERMINAL_CELL_STATES,
    StoredCellStatus,
)
from onolys_eval_backend.eval_sessions import canonical_sha256


class RouteSnapshot(BaseModel):
    version: Literal[1] = 1
    route: Route

    @property
    def alias(self) -> str:
        return f"eval-{canonical_sha256(self.model_dump(mode='json'))}"


class EvalCell(Doc):
    cell_id: str
    eval_run_id: str
    sid: str
    engine: Literal[*EVALUATION_IDS]
    combo_key: str
    repeat: int = Field(ge=0)
    route_snapshot: RouteSnapshot
    git_sha: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    status: StoredCellStatus = "pending"
    attempt: int = Field(default=0, ge=0)
    retry: int = Field(default=0, ge=0)
    max_attempts: int = Field(default=CELL_MAX_ATTEMPTS, ge=1)
    lease_owner: str | None = None
    lease_until: datetime | None = None
    started: datetime | None = None
    ended: datetime | None = None
    usage: dict[str, Any] = Field(default_factory=dict)
    timing: dict[str, float] = Field(default_factory=dict)
    error: dict[str, str] | None = None
    report: dict[str, Any] | None = None
    report_pointer: BlobPointer | None = None
    run_info: dict[str, Any] = Field(default_factory=dict)


def create_cell(db: Db, cell: EvalCell, *, owner: str) -> bool:
    ref = db.client.collection(CELLS_COLLECTION).document(cell.cell_id)

    def create(txn):
        existing = ref.get(transaction=txn)
        group = (db.client.collection(RUNS_COLLECTION).document(cell.eval_run_id)
                 .get(transaction=txn))
        session = db.client.collection(SESSIONS_COLLECTION).document(cell.sid).get(transaction=txn)
        if existing.exists:
            saved = EvalCell.model_validate(existing.to_dict())
            pivots = (
                "eval_run_id", "sid", "engine", "combo_key", "repeat", "route_snapshot", "git_sha"
            )
            if any(getattr(saved, name) != getattr(cell, name) for name in pivots):
                raise ValueError("Cell identity does not match the existing plan")
            return True
        data = group.to_dict() or {}
        if not session.exists:
            raise ValueError("Eval session not found")
        if data.get("cancel_requested") or data.get("status") not in ACTIVE_RUN_STATES:
            return False
        if (not owner or data.get("tick_owner") != owner or not data.get("tick_lease_until")
                      or datetime.fromisoformat(data["tick_lease_until"]) <= datetime.now(UTC)):
            return False
        if cell.status != "pending" or cell.attempt != 0:
            raise ValueError("A new cell must be pending")
        txn.create(ref, cell.to_store())
        return True

    return in_transaction(db, create)


def _cancelled_cell(now: datetime) -> dict:
    return {"status": "cancelled", "ended": now, "lease_owner": None, "lease_until": None}


def cancel_pending_cell(db: Db, cell_id: str, now: datetime) -> EvalCell | None:
    """Cancel an admitted cell that has no live worker claim."""
    ref = db.client.collection(CELLS_COLLECTION).document(cell_id)

    def cancel(txn):
        snap = ref.get(transaction=txn)
        if not snap.exists:
            return None
        cell = EvalCell.model_validate(snap.to_dict())
        if cell.status == "pending":
            parent = (db.client.collection(RUNS_COLLECTION).document(cell.eval_run_id)
                      .get(transaction=txn).to_dict() or {})
            if parent.get("cancel_requested"):
                updates = _cancelled_cell(now)
                txn.update(ref, updates)
                return cell.model_copy(update=updates)
        return cell

    return in_transaction(db, cancel)


def claim_cell(db: Db, cell_id: str, owner: str, now: datetime, until: datetime) -> str:
    if not owner or until <= now:
        raise ValueError("A live worker lease is required")
    ref = db.client.collection(CELLS_COLLECTION).document(cell_id)

    def claim(txn):
        snap = ref.get(transaction=txn)
        if not snap.exists:
            return "missing"
        cell = EvalCell.model_validate(snap.to_dict())
        group = (db.client.collection(RUNS_COLLECTION).document(cell.eval_run_id)
                 .get(transaction=txn))
        if cell.status in TERMINAL_CELL_STATES:
            return "terminal"
        if cell.status == "running" and cell.lease_until and cell.lease_until > now:
            return "busy"
        parent = group.to_dict() or {}
        if parent.get("cancel_requested") or parent.get("status") not in ACTIVE_RUN_STATES:
            txn.update(ref, _cancelled_cell(now))
            return "terminal"
        if cell.attempt >= cell.max_attempts:
            txn.update(ref, {"status": "failed", "ended": now,
                             "error": {"code": "attempts_exhausted"},
                             "lease_owner": None, "lease_until": None})
            return "terminal"
        txn.update(ref, {"status": "running", "attempt": cell.attempt + 1,
                         "retry": cell.attempt, "lease_owner": owner, "lease_until": until,
                         "started": cell.started or now})
        return "claimed"

    return in_transaction(db, claim)


_USAGE_FIELDS = ("calls", "input_tokens", "output_tokens", "cache_read_tokens",
                 "cache_write_tokens")


def merge_usage(prior: dict | None, new: dict | None) -> dict:
    """Add one attempt's usage to the usage already recorded for earlier attempts."""
    if not prior:
        return dict(new or {})
    if not new:
        return dict(prior)
    out = {k: (prior.get(k) or 0) + (new.get(k) or 0)
           for k in _USAGE_FIELDS if k in prior or k in new}
    if "cost_usd" in prior or "cost_usd" in new:
        costs = (prior.get("cost_usd"), new.get("cost_usd"))
        known = all(isinstance(c, (int, float)) for c in costs)
        out["cost_usd"] = sum(costs) if known else None
    return out


def finish_cell(
    db: Db, cell_id: str, owner: str, attempt: int, updates: dict,
    *, now: datetime | None = None,
) -> bool:
    stamp = now or datetime.now(UTC)
    ref = db.client.collection(CELLS_COLLECTION).document(cell_id)
    allowed = {"status", "usage", "timing", "error", "report", "report_pointer", "run_info"}
    if set(updates) - allowed or updates.get("status") not in TERMINAL_CELL_STATES:
        raise ValueError("Invalid cell result")

    def finish(txn):
        snap = ref.get(transaction=txn)
        if not snap.exists:
            return False
        cell = EvalCell.model_validate(snap.to_dict())
        parent = (db.client.collection(RUNS_COLLECTION).document(cell.eval_run_id)
                  .get(transaction=txn).to_dict() or {})
        if parent.get("status") not in ACTIVE_RUN_STATES:
            return False
        if (cell.status != "running" or cell.lease_owner != owner or cell.attempt != attempt
                or not cell.lease_until or cell.lease_until <= stamp):
            return False
        result = {**updates, "ended": stamp, "lease_owner": None, "lease_until": None}
        if cell.usage and "usage" in updates:
            result["usage"] = merge_usage(cell.usage, updates["usage"])
        # Validate before writing so malformed result fields cannot poison subsequent reads.
        EvalCell.model_validate({**cell.model_dump(), **result})
        txn.update(ref, result)
        return True

    return in_transaction(db, finish)


def retry_cell(db: Db, cell_id: str, owner: str, attempt: int | None = None,
               usage: dict | None = None) -> bool:
    """Release a cell for another attempt, recording the usage this attempt incurred."""
    ref = db.client.collection(CELLS_COLLECTION).document(cell_id)

    def release(txn):
        snap = ref.get(transaction=txn)
        if not snap.exists:
            return False
        cell = EvalCell.model_validate(snap.to_dict())
        if (cell.status != "running" or cell.lease_owner != owner
                or (attempt is not None and cell.attempt != attempt)):
            return False
        released = {"status": "pending", "lease_owner": None, "lease_until": None}
        if usage and usage.get("calls"):
            released["usage"] = merge_usage(cell.usage, usage)
        txn.update(ref, released)
        return True

    return in_transaction(db, release)


class CellOps:
    """Mixed into the repository; uses its `db` and `cells`."""

    def admit_cell(self, eval_run_id: str, owner: str, cell: EvalCell) -> bool:
        if cell.eval_run_id != eval_run_id:
            raise ValueError("Cell belongs to another eval run")
        return create_cell(self.db, cell, owner=owner)

    def get_cell(self, cell_id: str) -> EvalCell | None:
        try:
            return get_unowned_doc(self.db, self.cells.document(cell_id).path, EvalCell)
        except NotFoundError:
            return None

    def list_cells(self, eval_run_id: str) -> list[EvalCell]:
        return query_unowned(
            self.db, self.cells.id, EvalCell, where=(("eval_run_id", "==", eval_run_id),)
        ).items

    def claim_cell(self, cell_id: str, owner: str, now: datetime, until: datetime) -> str:
        return claim_cell(self.db, cell_id, owner, now, until)

    def cancel_pending_cell(self, cell_id: str, now: datetime) -> EvalCell | None:
        return cancel_pending_cell(self.db, cell_id, now)

    def finish_cell(self, cell_id: str, owner: str, attempt: int, updates: dict, **kwargs) -> bool:
        return finish_cell(self.db, cell_id, owner, attempt, updates, **kwargs)

    def retry_cell(self, cell_id: str, owner: str, attempt: int | None = None,
                   usage: dict | None = None) -> bool:
        return retry_cell(self.db, cell_id, owner, attempt, usage)

    def get_report(self, cell_id: str) -> dict | None:
        cell = self.get_cell(cell_id)
        if cell is None:
            return None
        return unpack(self.db.blobs, cell.report_pointer) if cell.report_pointer else cell.report

    def delete_cell(self, cell_id: str) -> None:
        cell = self.get_cell(cell_id)
        if cell and cell.report_pointer:
            self.db.blobs.delete(cell.report_pointer.key)
        self.db.blobs.delete_prefix(f"{REPORT_PREFIX}/{cell_id}/")
        self.cells.document(cell_id).delete()
