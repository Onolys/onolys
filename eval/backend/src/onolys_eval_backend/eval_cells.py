"""Immutable cell plans and fenced worker claims in eval-owned documents."""

import logging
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
from onolys_engine import PriceBook, Route, resolve_cost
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
    TERMINAL_RUN_STATES,
    ZERO_USAGE,
    StoredCellStatus,
)
from onolys_eval_backend.eval_sessions import canonical_sha256
from onolys_eval_backend.logs import emit

logger = logging.getLogger(__name__)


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
    attempt_owners: dict[str, str] = Field(default_factory=dict)
    attempt_usage: dict[str, dict[str, Any]] = Field(default_factory=dict)
    usage_accounted: bool = False
    usage_cost_usd: float = 0.0
    usage_unpriced: bool = False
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
        owners = {**cell.attempt_owners, str(cell.attempt + 1): owner}
        if cell.lease_owner:
            owners.setdefault(str(cell.attempt), cell.lease_owner)
        txn.update(ref, {"status": "running", "attempt": cell.attempt + 1,
                         "retry": cell.attempt, "lease_owner": owner, "lease_until": until,
                         "started": cell.started or now, "attempt_owners": owners})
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


def _cost(usage: dict, cell_id: str, model: str, prices: PriceBook | None) -> tuple[float, bool]:
    estimate = resolve_cost(usage, model, prices)
    if estimate is None:
        emit(logger, "cell_unpriced", logging.WARNING, model=model, cell=cell_id)
    return (estimate or 0.0), estimate is None


def _legacy_folded(cell: EvalCell, parent: dict) -> bool:
    """Old scheduler ticks credited usage when they saved this terminal cell reference."""
    refs = parent.get("sessions", {}).get(cell.sid, {}).get("runs", ())
    return any(ref["run_id"] == cell.cell_id and ref["status"] in TERMINAL_CELL_STATES
               and ref.get("error") != "scheduler_error" for ref in refs)


def _account_usage(txn, parent_ref, parent, cell, attempt_usage, prices) -> dict:
    """Credit usage in the same transaction as its cell ledger entry."""
    if parent.get("status") not in ACTIVE_RUN_STATES | TERMINAL_RUN_STATES:
        return {}
    accounted = cell.usage_accounted or _legacy_folded(cell, parent)
    model = cell.route_snapshot.route.litellm_id
    if cell.usage_accounted:
        prior_cost, prior_unpriced = cell.usage_cost_usd, cell.usage_unpriced
    elif cell.usage or accounted or attempt_usage is None:
        prior_cost, prior_unpriced = _cost(cell.usage, cell.cell_id, model, prices)
    else:
        prior_cost, prior_unpriced = 0.0, False
    new_cost, new_unpriced = (
        _cost(attempt_usage, cell.cell_id, model, prices) if attempt_usage else (0.0, False)
    )
    usage = merge_usage(cell.usage, attempt_usage)
    cost = prior_cost + new_cost
    unpriced = prior_unpriced or new_unpriced

    raw_delta = attempt_usage if accounted else usage
    total_usage = merge_usage(parent.get("usage", {**ZERO_USAGE, "cost_usd": 0.0}), raw_delta)
    # A late unpriced attempt changes the per-cell count only the first time.
    newly_unpriced = int(unpriced) - int(accounted and prior_unpriced)
    txn.update(parent_ref, {
        "usage": {key: value for key, value in total_usage.items()
                  if key in ZERO_USAGE or key == "cost_usd"},
        "cost_usd_est": parent.get("cost_usd_est", 0.0) + (new_cost if accounted else cost),
        "unpriced_units": parent.get("unpriced_units", 0) + newly_unpriced,
    })
    return {"usage": usage, "usage_accounted": True,
            "usage_cost_usd": cost, "usage_unpriced": unpriced}


def _save_attempt(
    db: Db, cell_id: str, owner: str, attempt: int | None, updates: dict, usage: dict | None,
    *, stamp: datetime | None = None, prices: PriceBook | None = None,
) -> bool:
    """Save an attempt once; apply its result or retry only under the current claim."""
    ref = db.client.collection(CELLS_COLLECTION).document(cell_id)

    def save(txn):
        snap = ref.get(transaction=txn)
        if not snap.exists:
            return False
        cell = EvalCell.model_validate(snap.to_dict())
        key = str(attempt if attempt is not None else cell.attempt)
        current = (cell.status == "running" and cell.lease_owner == owner
                   and key == str(cell.attempt))
        if not (current or cell.attempt_owners.get(key) == owner):
            return False
        parent_ref = db.client.collection(RUNS_COLLECTION).document(cell.eval_run_id)
        parent = parent_ref.get(transaction=txn).to_dict() or {}
        live = current and parent.get("status") in ACTIVE_RUN_STATES and (
            stamp is None or (cell.lease_until is not None and cell.lease_until > stamp)
        )
        changes = dict(updates) if live else {}
        if usage and any(usage.values()) and key not in cell.attempt_usage:
            credit = _account_usage(txn, parent_ref, parent, cell, usage, prices)
            if credit:
                changes.update(
                    credit, attempt_usage={**cell.attempt_usage, key: usage},
                    attempt_owners={**cell.attempt_owners, key: owner},
                )
        if changes:
            EvalCell.model_validate({**cell.model_dump(), **changes})
            txn.update(ref, changes)
        return live

    return in_transaction(db, save)


def finish_cell(
    db: Db, cell_id: str, owner: str, attempt: int, updates: dict,
    *, now: datetime | None = None, prices: PriceBook | None = None,
) -> bool:
    stamp = now or datetime.now(UTC)
    allowed = {"status", "usage", "timing", "error", "report", "report_pointer", "run_info"}
    if set(updates) - allowed or updates.get("status") not in TERMINAL_CELL_STATES:
        raise ValueError("Invalid cell result")
    result = {k: v for k, v in updates.items() if k != "usage"}
    return _save_attempt(db, cell_id, owner, attempt, {
        **result, "ended": stamp, "lease_owner": None, "lease_until": None,
    }, updates.get("usage"), stamp=stamp, prices=prices)


def retry_cell(db: Db, cell_id: str, owner: str, attempt: int | None = None,
               usage: dict | None = None, *, prices: PriceBook | None = None) -> bool:
    return _save_attempt(db, cell_id, owner, attempt, {
        "status": "pending", "lease_owner": None, "lease_until": None,
    }, usage, prices=prices)


def account_cell_usage(db: Db, cell_id: str, prices: PriceBook) -> None:
    """Reconcile cells carried over from before worker-side usage accounting."""
    ref = db.client.collection(CELLS_COLLECTION).document(cell_id)

    def account(txn):
        snap = ref.get(transaction=txn)
        if not snap.exists:
            return
        cell = EvalCell.model_validate(snap.to_dict())
        if cell.usage_accounted or cell.status not in TERMINAL_CELL_STATES:
            return
        parent_ref = db.client.collection(RUNS_COLLECTION).document(cell.eval_run_id)
        parent = parent_ref.get(transaction=txn).to_dict() or {}
        changes = _account_usage(txn, parent_ref, parent, cell, None, prices)
        if changes:
            txn.update(ref, changes)

    in_transaction(db, account)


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
                   usage: dict | None = None, **kwargs) -> bool:
        return retry_cell(self.db, cell_id, owner, attempt, usage, **kwargs)

    def account_cell_usage(self, cell_id: str, prices: PriceBook) -> None:
        account_cell_usage(self.db, cell_id, prices)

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
