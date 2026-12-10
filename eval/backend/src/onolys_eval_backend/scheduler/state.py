"""Group rollups and cancellation account for each terminal cell once."""

from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.constants import TERMINAL_CELL_STATES as RUN_TERMINAL
from onolys_eval_backend.errors import stored_error_code
from onolys_eval_backend.scheduler.plan import cell_key, cell_refs
from onolys_eval_backend.scheduler.recovery import utc_now


def _advance(entry: dict, cells: list[dict]) -> None:
    """Step the cursor over cancelled cells; the session is done past the last cell."""
    skipped = set(entry.get("skipped_idx", []))
    while entry["cursor"] in skipped:
        entry["cursor"] += 1
    if entry["cursor"] >= len(cells):
        entry["state"] = "done"


def fail_cell(doc: dict, entry: dict, cell: dict, cells: list[dict], code: ErrorCode) -> None:
    """Fail one cell after its bounded scheduler error budget."""
    ref = next((r for r in entry["runs"] if r["run_id"] == entry["active_run_id"]), None) \
        if entry["active_run_id"] else None
    if ref is None:
        ref = {"run_id": None, "combo_key": cell["combo_key"], "engine": cell["engine"],
               "repeat": cell["repeat"], "attempt": len(cell_refs(entry, cell))}
        entry["runs"].append(ref)
    ref.update(status="failed", error=code.code)
    entry["active_run_id"] = None
    entry["state"] = "pending"
    entry["cursor"] += 1
    doc["completed_units"] += 1
    doc["failed_units"] += 1
    _advance(entry, cells)


def fold_session(services, doc: dict, sid: str, cells: list[dict], run=None) -> str | None:
    """Advance one terminal native cell exactly once under the group lease."""
    entry = doc["sessions"][sid]
    run = run or services.repository.get_cell(entry["active_run_id"])
    if run is None or run.status not in RUN_TERMINAL:
        return
    ref = next(r for r in entry["runs"] if r["run_id"] == run.cell_id)
    ref["status"] = run.status
    if code := stored_error_code(run.error):
        ref["error"] = code
    entry["active_run_id"] = None
    entry["state"] = "pending"
    entry["cursor"] += 1
    doc["completed_units"] += int(run.status != "cancelled")
    doc["done_units"] += int(run.status == "done")
    doc["failed_units"] += int(run.status == "failed")
    doc["cancelled_units"] += int(run.status == "cancelled")
    _advance(entry, cells)
    return run.cell_id


def record_started(entry, cell, run_id, attempt):
    """Store the attempt reference and mark it as the session's active work."""
    entry["runs"].append({
        "run_id": run_id, "combo_key": cell["combo_key"], "engine": cell["engine"],
        "repeat": cell["repeat"], "attempt": attempt, "status": "running",
    })
    entry["active_run_id"] = run_id
    entry["state"] = "running"


def rollup(doc: dict) -> None:
    """Set the run's final status and finish time once every unit is accounted for."""
    if doc["completed_units"] + doc["cancelled_units"] < doc["total_units"]:
        return
    done = doc["done_units"]
    if doc.get("cancel_requested"):
        doc["status"] = "partial" if done else "cancelled"
    elif done == doc["total_units"]:
        doc["status"] = "done"
    elif done:
        doc["status"] = "partial"
    elif doc["cancelled_units"] and not doc["failed_units"]:
        doc["status"] = "cancelled"  # cancel: no run done, even if in-flight ones failed
    else:
        doc["status"] = "failed"
    doc["finished_at"] = utc_now().isoformat()


def cancel_cells(doc: dict, cells: list[dict]) -> None:
    """Cancel only work that has not started; preserve every in-flight result."""
    for sid, entry in doc["sessions"].items():
        if sid in doc.get("_unreadable_sessions", set()):
            continue
        gone = set(entry.setdefault("skipped_idx", []))
        start = entry["cursor"] + int(bool(entry["active_run_id"]))
        for idx in range(start, len(cells)):
            if idx in gone:
                continue
            cell = cells[idx]
            entry["runs"].append({
                "run_id": None, "combo_key": cell["combo_key"], "engine": cell["engine"],
                "repeat": cell["repeat"], "attempt": 0, "status": "cancelled",
            })
            entry["skipped_idx"].append(idx)
            doc["cells_wait"].pop(cell_key(sid, cell), None)
            doc["cancelled_units"] += 1
        if not entry["active_run_id"]:
            _advance(entry, cells)


# The save transaction adds usage from fresh cell reads to the current totals.
STATE_KEYS = (
    "sessions", "cells_wait", "completed_units",
    "done_units", "failed_units", "cancelled_units", "status",
    )

