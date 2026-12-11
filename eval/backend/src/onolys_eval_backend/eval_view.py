"""Project eval-owned sessions and cells into the public unit and compare views."""

import hashlib
import logging

from onolys_eval.adapters import report_scores

from onolys_eval_backend.constants import DETECT_ENGINE, DETECTION_SCHEMA, ZERO_USAGE
from onolys_eval_backend.detection import detection_roles
from onolys_eval_backend.errors import stored_error_code
from onolys_eval_backend.logs import emit
from onolys_eval_backend.scheduler.plan import plan_cells

logger = logging.getLogger(__name__)


def placeholder_unit_id(sid: str, cell: dict, attempt: int = 0) -> str:
    """Give a planned cell a stable ID until a run record is assigned."""
    raw = f"{sid}|{cell['engine']}|{cell['combo_key']}|{cell['repeat']}|{attempt}"
    return "cell-" + hashlib.sha256(raw.encode()).hexdigest()[:24]


def _ordered_sessions(doc):
    """Keep session projections in the order saved when the eval run was created."""
    return sorted(doc["sessions"].items(), key=lambda item: item[1]["order"])


def _gold_ref(services, sid, sessions):
    """Read the pinned human-label reference from an optionally preloaded session."""
    session = services.repository.get_session(sid) if sessions is None else sessions[sid]
    return session.gold_ref.model_dump() if session and session.gold_ref else None


def load_report(services, cell: dict) -> dict | None:
    """Read a cell's saved report if the cell has an assigned run ID."""
    return services.repository.get_report(cell["run_id"]) if cell.get("run_id") else None


def detection_verdict(report: object) -> bool | None:
    """Read the boolean verdict of a valid detection output."""
    if not isinstance(report, dict) or report.get("schema") != DETECTION_SCHEMA:
        return None
    correct = report.get("correct")
    return correct if isinstance(correct, bool) else None


def _cells(services, doc, *, sessions=None):
    """Combine the plan and saved attempts so even unstarted repeats appear in the view."""
    native = {cell.cell_id: cell
              for cell in services.repository.list_cells(doc["eval_run_id"])}
    detection = doc["engine"] == DETECT_ENGINE
    litellm_id = doc["route_snapshot"]["route"]["litellm_id"]
    out = []
    for sid, entry in _ordered_sessions(doc):
        gold_ref = _gold_ref(services, sid, sessions)
        for plan in plan_cells(doc):
            refs = [ref for ref in entry["runs"]
                    if (ref["engine"], ref["combo_key"], ref["repeat"])
                    == (plan["engine"], plan["combo_key"], plan["repeat"])]
            if not refs:
                refs = [{"run_id": None, "attempt": 0, "status": "queued"}]
            for ref in refs:
                cell = native.get(ref["run_id"])
                if cell and cell.sid != sid:
                    cell = None
                usage = cell.usage if cell else None
                info = None
                if cell:
                    info = {**cell.run_info, "usage": {**ZERO_USAGE, **usage}}
                    if cell.attempt_usage:
                        info["cost_usd_est"] = None if cell.usage_unpriced else cell.usage_cost_usd
                    elif not detection:
                        info["cost_usd_est"] = services.prices.estimate(usage, litellm_id).cost_usd
                code = stored_error_code(cell.error_code if cell else ref.get("error_code"))
                projected = {
                    "sid": sid, "dataset_session_id": entry["dataset_session_id"],
                    "engine": plan["engine"], "combo_key": plan["combo_key"],
                    "repeat": plan["repeat"], "attempt": max(cell.attempt - 1, 0) if cell else 0,
                    "run_id": ref["run_id"],
                    "status": ("queued" if cell.status == "pending" else cell.status)
                    if cell else ref["status"],
                    "started": cell.started.isoformat() if cell and cell.started else None,
                    "ended": cell.ended.isoformat() if cell and cell.ended else None,
                    "error_code": code.code if code else None,
                    "run_info": info,
                    "gold_ref": gold_ref,
                }
                if detection and cell and cell.status == "done":
                    if cell.report_pointer is None:
                        projected["detection_verdict"] = detection_verdict(cell.report)
                    else:
                        projected["detection_overflow_cell"] = cell
                out.append((projected, plan, entry, cell))
    return out


def list_cells(services, eval_run_id: str, doc: dict | None = None, *, sessions=None) -> list[dict]:
    """Expose planned and saved attempts for comparison, with an empty list for a missing run."""
    doc = doc if doc is not None else services.repository.get_run(eval_run_id)
    return [item[0] for item in _cells(services, doc, sessions=sessions)] if doc else []


def _scores(services, cell):
    """Score the saved report and return a warning if scores are unavailable."""
    try:
        report = load_report(services, cell)
        if report is not None:
            return report_scores(report).model_dump(mode="json"), []
    except (KeyError, ValueError, TypeError):
        emit(logger, "scores_unavailable", logging.WARNING, run_id=cell["run_id"])
    return None, ["Scores unavailable: the report could not be scored."]


def live_counts(units):
    """Count queued and running units among the final attempts shown for a run."""
    finals = [unit for unit in units if unit["final"]]
    return {"running_units": sum(unit["status"] == "running" for unit in finals),
            "queued_units": sum(unit["status"] == "queued" for unit in finals)}


def build_units(services, doc):
    """Build the progress view with stages for running cells and scores for finished cells."""
    triples = _cells(services, doc)
    units = []
    for sid, _ in _ordered_sessions(doc):
        for cell, plan, _, native in (item for item in triples if item[0]["sid"] == sid):
            unit = {
                "unit_id": cell["run_id"] or placeholder_unit_id(sid, cell),
                "session_id": cell["dataset_session_id"], "run_id": cell["run_id"],
                "attempt": cell["attempt"], "final": True,
                "engine": cell["engine"], "combo": plan["combo"], "combo_key": cell["combo_key"],
                "repeat": cell["repeat"], "status": cell["status"],
                "error_code": cell["error_code"],
                "started": cell["started"], "ended": cell["ended"], "run_info": cell["run_info"],
                "cost_usd_est": (cell["run_info"] or {}).get("cost_usd_est"),
            }
            if cell["status"] == "running":
                unit["stage"] = native.run_info.get("stage") or "starting"
            if cell["status"] == "done" and cell["engine"] != DETECT_ENGINE:
                unit["scores"], warnings = _scores(services, cell)
                if warnings:
                    unit["warnings"] = warnings
            units.append(unit)
    return units


def output_for(services, doc, unit_id):
    """Read output for a unit in this run and display detection results by role."""
    sessions = doc["sessions"]
    cell = services.repository.get_cell(unit_id)
    if cell is None or cell.eval_run_id != doc["eval_run_id"] or cell.sid not in sessions:
        return None
    report = services.repository.get_report(cell)
    correct = detection_verdict(report)
    if correct is None:
        return report
    return {**report, **detection_roles(correct)}
