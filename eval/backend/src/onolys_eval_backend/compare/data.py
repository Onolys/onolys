"""Session metrics, operations and the n/a reasons for the selected runs."""
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any

from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import PriceBook
from onolys_eval.metrics.agreement import NOT_LABELED, SessionInput, compute_metrics
from onolys_eval.metrics.lines import LineSession, line_cohort, line_result
from onolys_eval.metrics.operations import (
    cost_cell,
    coverage,
    excluded,
    final_attempts,
    gate,
    operational,
    split_parsed,
)
from onolys_eval.metrics.slots import SlotMetrics, compute_slot_metrics
from onolys_eval.summary.source import SourceNotFound

from onolys_eval_backend.compare.errors import CompareError, GoldHashMismatch, ReadLimitExceeded
from onolys_eval_backend.compare.loader import CompareLoader, CompareProjection

NO_LINE_LABELS = "no human line labels"


@dataclass
class CompareData:
    """Everything the metrics read for one selection of eval runs."""
    loader: CompareLoader
    projection: CompareProjection
    combos: list
    keys: list
    sessions: list
    line_sessions: list
    metrics: Any
    ops: dict
    common: dict

    @cached_property
    def dataset_info(self):
        """Label coverage and notes from the uploaded dataset manifest."""
        return self.loader.source.dataset_info(self.projection.group.get("dataset_id"))

    @property
    def dataset_notes(self):
        """Show the manifest's notes, or an empty list if the manifest is unavailable."""
        return self.dataset_info["dataset_notes"]

    @cached_property
    def line_result(self):
        """Line metrics of the paired cohort, computed once for all line metrics."""
        return line_result(self)

    @cached_property
    def slot_result(self) -> SlotMetrics:
        """Slot metrics of the paired cohort, computed once for all slot metrics."""
        codes, keys, paired = line_cohort(self)
        return compute_slot_metrics(paired, keys, codes)

    def unmet(self, need: str) -> str | None:
        """The n/a reason when a metric's `need` is not met by this data, else None."""
        humans = [s.human for s in self.sessions]
        if need == "human_counts":
            ok = any(h.counts for h in humans)
        elif need == "human_globals":
            ok = any(h.globals for h in humans)
        elif need == "human_lines":
            ok = any(h.utterance_codes is not None for h in humans)
        else:
            raise ValueError(f"unknown need {need!r}")
        return None if ok else NO_LINE_LABELS if need == "human_lines" else NOT_LABELED


def read_selected(run_ids: Sequence[str], read):
    """Call `read` for the selected runs; unavailable or changed input is a `CompareError`."""
    try:
        return read()
    except SourceNotFound as exc:
        raise CompareError(
            ErrorCode.NOT_FOUND,
            f"at least one of the {len(run_ids)} selected runs is no longer available",
        ) from exc
    except GoldHashMismatch as exc:
        raise CompareError(
            ErrorCode.CONFLICT, f"gold changed since the selected runs {sorted(run_ids)} were saved"
        ) from exc
    except ReadLimitExceeded as exc:
        raise CompareError(
            ErrorCode.INVALID_PARAMETERS,
            f"at least one of the {len(run_ids)} selected runs exceeds the compare read limit",
        ) from exc


def require_ready(run_ids: Sequence[str], group: dict, attempts: Sequence[dict], *,
                  compare_failed: bool = False) -> None:
    """Raise unless every selected run has ended and can be compared."""
    blocked = gate(group, attempts, compare_failed=compare_failed)
    if blocked:
        raise CompareError(
            ErrorCode.INVALID_STATE, f"runs {sorted(run_ids)} cannot be compared yet: {blocked}"
        )


def load_projection(loader: CompareLoader, run_ids: Sequence[str]) -> CompareProjection:
    """Load saved runs and check that the selection is ready for comparison."""
    projection = read_selected(run_ids, lambda: loader.load(run_ids))
    require_ready(run_ids, projection.group, projection.attempts)
    return projection


def comparison_common(group, selected, final, unscored, *, paired, has_human=False,
                      extra_excluded=(), score_coverage=False):
    """Build the shared combination, session, coverage and exclusion fields."""
    cov = coverage(group, final, unscored)
    progress = group["progress"]
    if (progress["done_units"] < progress["total_units"]
            or any(c["status"] != "done" for c in selected)
            or (score_coverage and cov["runs_done"] < cov["runs_total"])):
        cov["eval_status"] = "partial"
    return {
        "run_ids": [c["combo_key"] for c in selected],
        "pairing": {"paired": paired, "of": group["session_count"]},
        "has_human": has_human,
        "combos": [{field: c.get(field) for field in (
            "combo_key", "label", "engine", "engine_version", "status", "failed_units",
            "model", "tier", "effort")} for c in selected],
        "coverage": cov,
        "session_labels": {s["session_id"]: s["dataset_session_id"] for s in group["sessions"]},
        "excluded": [*excluded(final, unscored), *extra_excluded],
    }


def selected_combos(group: dict, run_ids: Sequence[str]) -> list[dict]:
    """Return combo metadata in the order requested by the caller."""
    available = {c["combo_key"]: c for c in group["combos"]}
    return [available[key] for key in run_ids]


def load_compare_data(loader: CompareLoader, prices: PriceBook,
                      run_ids: Sequence[str]) -> CompareData:
    """Read selected runs and compute session metrics and operations."""
    projection = load_projection(loader, run_ids)
    group = projection.group
    keys = list(run_ids)
    selected = selected_combos(group, keys)
    pairs = [(r.cell, r.parsed) for r in projection.runs]
    runs, bad = split_parsed(pairs)
    sessions = [SessionInput(sid, s.gold, runs.get(sid, {}))
                for sid, s in projection.sessions.items()]
    line_sessions = [LineSession(sid, s.gold, s.turns, runs.get(sid, {}))
                     for sid, s in projection.sessions.items() if not s.transcript_changed]
    metrics = compute_metrics(sessions, keys)
    # Operational metadata comes from saved run records for completed runs, including their
    # pinned route cost. Failed cells retain the eval run's saved usage/error metadata.
    docs = {r.cell["run_id"]: r.doc for r in projection.runs}
    attempts = []
    for original in projection.attempts:
        cell = dict(original)
        doc = docs.get(cell.get("run_id"), {})
        for field in ("started", "ended"):
            if doc.get(field) is not None:
                cell[field] = doc[field]
        if "usage" in doc:
            cell["run_info"] = {**doc.get("run_info", {}), "usage": doc["usage"]}
        attempts.append(cell)
    ops = operational(attempts, selected, prices, bad)
    for combo in selected:
        key = combo["combo_key"]
        mine = [r for r in projection.runs if r.cell["combo_key"] == key
                and r.doc.get("usage") is not None]
        costs = [r.cost.cost_usd for r in mine]
        final_failed = [c for c in final_attempts(attempts)
                        if c["combo_key"] == key and c["status"] == "failed"]
        for failed in final_failed:
            info = failed.get("run_info") or {}
            if info.get("usage") is not None:
                cost = (info["cost_usd_est"] if "cost_usd_est" in info else
                        prices.estimate(info["usage"], combo["litellm_id"]).cost_usd)
                costs.append(cost)
        if costs:
            unknown = next(("no price for " + r.doc["route_snapshot"]["route"]["litellm_id"]
                            for r in mine if r.cost.cost_usd is None),
                           "no price for " + combo["litellm_id"])
            ops[key]["cost"] = cost_cell(costs, unknown)
    common = comparison_common(
        group, selected, final_attempts(projection.attempts), bad,
        paired=sum(all(key in result for key in keys) for result in runs.values()),
        has_human=any(s.gold.counts or s.gold.globals or s.gold.quality_label
                      or s.gold.utterance_codes is not None for s in projection.sessions.values()),
        extra_excluded=metrics.excluded,
    )
    return CompareData(loader, projection, selected, keys, sessions, line_sessions,
                       metrics, ops, common)
