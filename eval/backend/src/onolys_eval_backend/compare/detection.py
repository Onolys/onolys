"""Clinician-detection compare: a thin loader beside `loader.py`, for detection runs only.

It reuses the loader's selection checks and pairing, then reads the saved verdicts and costs
from the projected cells. Reports stored in Cloud Storage are read only when needed."""
from collections.abc import Sequence
from dataclasses import dataclass

from onolys_eval.metrics.operations import final_attempts, operational

from onolys_eval_backend.compare.data import (
    comparison_common,
    read_selected,
    require_ready,
    selected_combos,
)
from onolys_eval_backend.compare.loader import CompareLoader, CompareProjection


@dataclass
class DetectionData:
    """Everything the detection metrics and the report envelope read for one selection."""
    projection: CompareProjection  # group and all attempts; no sessions or runs are parsed
    keys: list
    session_ids: list
    cells: list
    correct: dict
    models: dict
    ops: dict
    common: dict
    dataset_info: dict


def load_detection_data(loader: CompareLoader, run_ids: Sequence[str]) -> DetectionData:
    """Read detection runs on one session set and build the metrics' `data`."""
    _, group, cells = read_selected(run_ids, lambda: loader.pin(run_ids))
    require_ready(run_ids, group, cells, compare_failed=True)
    keys = list(run_ids)
    selected = selected_combos(group, keys)
    final = final_attempts(cells)
    correct, unscored = {}, set()
    for cell in final:
        if cell["status"] != "done":
            continue
        key = (cell["sid"], cell["combo_key"], cell["repeat"])
        verdict = loader.source.detection_verdict(cell) if cell.get("run_id") else None
        if verdict is None:
            unscored.add(key)
        else:
            correct[key] = verdict
    session_ids = [entry["session_id"] for entry in group["sessions"]]
    scored = {(sid, key) for sid, key, _ in correct}
    paired = sum(all((sid, key) in scored for key in keys) for sid in session_ids)
    common = comparison_common(group, selected, final, unscored,
                               paired=paired, score_coverage=True)
    return DetectionData(
        CompareProjection(group, {}, (), tuple(cells)), keys, session_ids, cells, correct,
        {c["combo_key"]: c["litellm_id"] for c in selected},
        operational(cells, selected, unparseable=unscored, include_cancelled_cost=True), common,
        loader.source.dataset_info(group.get("dataset_id")))
