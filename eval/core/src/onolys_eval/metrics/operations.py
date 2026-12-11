"""Run selection, cost, time, coverage, excluded runs and status gating.

Pure: no I/O, no clock. Inputs are `EvalRunSource.cells` dicts and the grouping doc. Only the
highest `attempt` per (session, combo, repeat) counts; earlier attempts feed only the time
footnote (`retried_runs`). Only `done` and parseable runs are compared; everything else is
reported in `excluded` / `coverage`, never imputed and never 0.
"""
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from ..summary.projections import ParsedRun
from ..summary.source import PriceLookup
from .agreement import NO_PAIRED
from .registry import MetricResult, Row, metric

NOT_FINISHED = "not_finished"
NO_COMPLETED_RUNS = "no_completed_runs"
_UNFINISHED = frozenset({"queued", "running", "deleting"})
_NOT_STARTED = frozenset({"queued", "running", None})

CellKey = tuple[str, str, int]  # (session_id, combo_key, repeat)


def _key(c: Mapping[str, Any]) -> CellKey:
    """Identify the session, combo, and repeat shared by attempts of the same run."""
    return (c["sid"], c["combo_key"], c["repeat"])


def final_attempts(cells: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Highest attempt per (sid, combo_key, repeat); first-seen cell order kept."""
    best: dict[CellKey, Mapping[str, Any]] = {}
    for c in cells:
        k = _key(c)
        if k not in best or c["attempt"] > best[k]["attempt"]:
            best[k] = c
    return [dict(c) for c in best.values()]


def split_parsed(pairs: Iterable[tuple[Mapping[str, Any], ParsedRun]]
                 ) -> tuple[dict[str, dict[str, list[ParsedRun]]], set[CellKey]]:
    """(done cell, parsed run) pairs -> {sid: {combo_key: [ok runs]}} and the unparseable keys."""
    runs: dict[str, dict[str, list[ParsedRun]]] = {}
    bad: set[CellKey] = set()
    for c, parsed in pairs:
        if parsed.status != "ok":
            bad.add(_key(c))
            continue
        runs.setdefault(c["sid"], {}).setdefault(c["combo_key"], []).append(parsed)
    return runs, bad


def _seconds(c: Mapping[str, Any]) -> float | None:
    """Measure elapsed wall time from the saved timestamps, or give None if either is absent."""
    if not c.get("started") or not c.get("ended"):
        return None
    return (datetime.fromisoformat(c["ended"]) - datetime.fromisoformat(c["started"])).total_seconds()


def _error_code(c: Mapping[str, Any]) -> str:
    """Read the recorded failure code, falling back to unknown when it is unavailable."""
    code = c.get("error_code")
    return code if isinstance(code, str) and code else "unknown"


def cost_cell(costs: Sequence[float | None], unpriced_reason: str) -> dict[str, Any]:
    """Total and mean cost over runs; one unpriced run (None) makes the cell n/a."""
    if not costs:
        return {"total_usd": None, "per_run_usd": None, "n": 0,
                "na": {"reason": "no usage recorded"}}
    unpriced = None in costs
    return {"total_usd": None if unpriced else sum(costs),
            "per_run_usd": None if unpriced else sum(costs) / len(costs),
            "n": len(costs), "na": {"reason": unpriced_reason} if unpriced else None}


def cost_for_cells(cells: Iterable[Mapping[str, Any]], model: str,
                   prices: PriceLookup | None = None, *,
                   include_cancelled: bool = False) -> dict[str, Any]:
    """Sum saved costs or estimates across eligible terminal cells with recorded usage."""
    statuses = ("done", "failed", "cancelled") if include_cancelled else ("done", "failed")
    info = [(c.get("run_info") or {}) for c in cells if c["status"] in statuses]
    if prices is None:
        costs = [row["cost_usd_est"] for row in info if "cost_usd_est" in row]
    else:
        costs = [prices.estimate(row["usage"], model).cost_usd for row in info
                 if row.get("usage") is not None]
    return cost_cell(costs, f"no price for {model}")


def operational(cells: Sequence[Mapping[str, Any]], combos: Sequence[Mapping[str, Any]],
                prices: PriceLookup | None = None, unparseable: Collection[CellKey] = (), *,
                include_cancelled_cost: bool = False,
                ) -> dict[str, dict[str, Any]]:
    """Per combo `{time, cost, failures}` from ALL attempts' cells (final attempts are picked here).

    time: mean `ended - started` over final done/failed runs with both set; `retried_runs` counts
    (session, repeat) cells that needed more than one attempt. Cost sums usage across eligible
    final cells, optionally including cancelled cells. Failures count final failed runs by
    error code plus unparseable done runs."""
    attempts: dict[CellKey, int] = {}
    for c in cells:
        attempts[_key(c)] = attempts.get(_key(c), 0) + 1
    final = final_attempts(cells)
    out: dict[str, dict[str, Any]] = {}
    for combo in combos:
        ck, model = combo["combo_key"], combo["litellm_id"]
        mine = [c for c in final if c["combo_key"] == ck]
        observed = [c for c in mine if c["status"] in ("done", "failed")]
        secs = [s for s in map(_seconds, observed) if s is not None]
        codes: dict[str, int] = {}
        for c in observed:
            code = _error_code(c) if c["status"] == "failed" else (
                "unparseable" if _key(c) in unparseable else None)
            if code:
                codes[code] = codes.get(code, 0) + 1
        out[ck] = {
            "time": {"mean_seconds": sum(secs) / len(secs) if secs else None, "n": len(secs),
                     "retried_runs": sum(1 for c in mine if attempts[_key(c)] > 1)},
            "cost": cost_for_cells(mine, model, prices, include_cancelled=include_cancelled_cost),
            "failures": [{"code": k, "count": codes[k]} for k in sorted(codes)]}
    return out


def _reason(c: Mapping[str, Any], unparseable: Collection[CellKey]) -> tuple[str, str | None] | None:
    """(reason, failed_code): the code is set only for a failed run."""
    status = c["status"]
    if status == "done":
        return ("unparseable", None) if _key(c) in unparseable else None
    if status == "failed":
        return "failed", _error_code(c)
    if status == "cancelled":
        return "cancelled", None
    return ("not_started", None) if status in _NOT_STARTED else ("failed", status)


def excluded(final: Iterable[Mapping[str, Any]], unparseable: Collection[CellKey] = ()
             ) -> list[dict[str, Any]]:
    """Final-attempt cells not compared: {session_id, combo_key, repeat, reason[, failed_code]}."""
    out = []
    for c in final:
        found = _reason(c, unparseable)
        if found:
            reason, code = found
            out.append({"session_id": c["sid"], "combo_key": c["combo_key"], "repeat": c["repeat"],
                        "reason": reason, **({"failed_code": code} if code else {})})
    return out


def coverage(eval_run: Mapping[str, Any], final: Sequence[Mapping[str, Any]],
             unparseable: Collection[CellKey] = ()) -> dict[str, Any]:
    """Count parseable completed runs out of all final attempts and include the evaluation status."""
    return {
        "eval_status": eval_run["status"],
        "cancelled_at": eval_run.get("cancelled_at"),
        "runs_done": sum(1 for c in final if c["status"] == "done" and _key(c) not in unparseable),
        "runs_total": len(final)}


def gate(eval_run: Mapping[str, Any], cells: Sequence[Mapping[str, Any]], *,
         compare_failed: bool = False) -> str | None:
    """None = compare (200); else the 409 code: `not_finished` or `no_completed_runs`."""
    if eval_run["status"] in _UNFINISHED:
        return NOT_FINISHED
    statuses = {c["status"] for c in final_attempts(cells)}
    if "done" not in statuses and not (compare_failed and "failed" in statuses):
        return NO_COMPLETED_RUNS
    return None


def valid(cell: Mapping[str, Any], field: str) -> bool:
    """Require a populated value, at least one observation, and no unavailable reason."""
    return cell.get(field) is not None and cell.get("n", 0) > 0 and not cell.get("na")


def frontier(errors: Mapping[str, Mapping[str, Any]],
             operations: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Pareto frontier of mean cost per run and Count error; ties remain on the frontier.

    Only points on the frontier are returned in `points`. `dominated` contains the other
    priced, comparable points, and `unpriced` lists valid errors without a price.
    """
    points, unpriced, unavailable = [], [], []
    for combo, error in errors.items():
        if not valid(error, "off"):
            unavailable.append({"combo_key": combo, "n": 0, "na": {
                "reason": (error.get("na") or {}).get("reason", NO_PAIRED)}})
            continue
        cost = operations.get(combo, {}).get("cost", {})
        point = {"combo_key": combo, "count_error": error["off"], "n": error["n"]}
        if not valid(cost, "per_run_usd"):
            unpriced.append({**point, "cost_per_run_usd": None,
                             "na": cost.get("na") or {"reason": "no usage recorded"}})
        else:
            points.append({**point, "cost_per_run_usd": cost["per_run_usd"], "cost_n": cost["n"]})
    kept, dominated = [], []
    for p in points:
        dominated_by_other = any(
            q["cost_per_run_usd"] <= p["cost_per_run_usd"] and q["count_error"] <= p["count_error"]
            and (q["cost_per_run_usd"] < p["cost_per_run_usd"] or q["count_error"] < p["count_error"])
            for q in points)
        (dominated if dominated_by_other else kept).append(p)
    return {"points": kept, "dominated": dominated, "unpriced": unpriced, "unavailable": unavailable}


def _operational_values(data, *, include_failed: bool) -> dict[str, dict[str, float | None]]:
    """Observed failures, cost and time per combo, optionally including wholly failed runs."""
    final = final_attempts(data.projection.attempts)
    finished = {c["combo_key"] for c in final if c["status"] in ("done", "failed")}
    succeeded = {c["combo_key"] for c in final if c["status"] == "done"}
    failed_only = finished - succeeded
    return {key: {
        "failures": sum(f["count"] for f in data.ops[key]["failures"]) if key in finished else None,
        "cost": data.ops[key]["cost"]["per_run_usd"]
                if data.ops[key]["cost"]["n"] and not data.ops[key]["cost"]["na"] else None,
        "time": data.ops[key]["time"]["mean_seconds"] if data.ops[key]["time"]["n"] else None}
        for key in data.keys if include_failed or key not in failed_only}


def _operational_rows(name: str, data, combos: Sequence[str], *,
                      include_failed: bool = False) -> MetricResult:
    """Expose rankable values with their sample sizes and retain raw cells for display."""
    values = _operational_values(data, include_failed=include_failed)
    rows = []
    for key in combos:
        value = values.get(key, {}).get(name)
        cell = data.ops[key][name] if key in data.ops else None
        n = int(value is not None)
        reason = "no observed value"
        if key in values and name in ("cost", "time"):
            n = cell["n"]
            reason = (cell.get("na") or {}).get("reason", reason)
        rows.append(Row(f"ops_{name}", key, value=value, n=n,
                        na=None if value is not None else {"reason": reason},
                        extra={"cell": cell} if cell is not None else {}))
    return MetricResult(rows)


@metric("ops_failures", better="lower")
def ops_failures(data, combos: Sequence[str], *, include_failed: bool = False, **opts) -> MetricResult:
    """Failed or unparseable final runs; lowest observed wins, ties kept."""
    return _operational_rows("failures", data, combos, include_failed=include_failed)


@metric("ops_cost", better="lower")
def ops_cost(data, combos: Sequence[str], **opts) -> MetricResult:
    """Mean cost per run in USD."""
    return _operational_rows("cost", data, combos)


@metric("ops_time", better="lower")
def ops_time(data, combos: Sequence[str], **opts) -> MetricResult:
    """Mean wall-clock seconds per run."""
    return _operational_rows("time", data, combos)
