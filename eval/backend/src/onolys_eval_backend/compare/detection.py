"""Clinician-detection compare: a thin loader beside `loader.py`, for detection runs only.

It reuses the loader's selection checks and pairing, then reads each done cell's `detection.v1`
report into the `data` the detection metrics read (`keys`, `session_ids`, `cells`, `correct`,
`models`, `prices`). No transcripts or human labels are involved."""
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from onolys_engine import PriceBook
from onolys_eval.metrics.operations import coverage, excluded, final_attempts, gate, operational
from onolys_eval.summary.source import SourceNotFound

from onolys_eval_backend.compare.errors import CompareError, GoldHashMismatch, ReadLimitExceeded
from onolys_eval_backend.compare.loader import CompareLoader, CompareProjection

DETECTION_SCHEMA = "detection.v1"


@dataclass
class DetectionData:
    """Everything the detection metrics and the report envelope read for one selection."""
    projection: CompareProjection  # group and all attempts; no sessions or runs are parsed
    combos: list
    keys: list
    session_ids: list
    cells: list
    correct: dict
    models: dict
    prices: PriceBook
    ops: dict
    common: dict
    dataset_info: dict

    def envelope(self) -> dict[str, Any]:
        """The fields every report carries: run header, combos, coverage, exclusions, labels."""
        group = self.projection.group
        header = {"name": group.get("name"), "dataset_id": group.get("dataset_id"),
                  "sessions": len(self.session_ids), "repeats": group["repeats"],
                  "progress": group["progress"], "pairing": self.common["pairing"],
                  "label_coverage": self.dataset_info["label_coverage"],
                  "coverage": self.common["coverage"]}
        return {**self.common, "header": header}


def _verdict(loader: CompareLoader, cell: dict) -> bool | None:
    """The stored correctness of a done cell, or None when its report is missing or foreign."""
    try:
        report = loader.source.report(cell["source_sid"], cell["run_id"])["report"]
    except SourceNotFound:
        return None
    correct = report.get("schema") == DETECTION_SCHEMA and report.get("correct")
    return correct if isinstance(correct, bool) else None


def load_detection_data(loader: CompareLoader, run_ids: Sequence[str]) -> DetectionData:
    """Read detection runs on one session set and build the metrics' `data`."""
    try:
        _, group, cells = loader.pin(run_ids)
    except SourceNotFound:
        raise CompareError(404, "not_found") from None
    except GoldHashMismatch:
        raise CompareError(409, "gold_changed") from None
    except ReadLimitExceeded:
        raise CompareError(409, "compare_limit_exceeded") from None
    code = gate(group, cells)
    if code:
        raise CompareError(409, code)
    available = {c["combo_key"]: c for c in group["combos"]}
    keys = list(run_ids)
    selected = [available[k] for k in keys]
    final = final_attempts(cells)
    correct, unscored = {}, set()
    for cell in final:
        if cell["status"] != "done" or not cell.get("run_id"):
            continue
        key = (cell["sid"], cell["combo_key"], cell["repeat"])
        verdict = _verdict(loader, cell)
        if verdict is None:
            unscored.add(key)
        else:
            correct[key] = verdict
    session_ids = [entry["session_id"] for entry in group["sessions"]]
    paired = sum(all(any(k[0] == sid and k[1] == key for k in correct) for key in keys)
                 for sid in session_ids)
    progress = group["progress"]
    cov = coverage(group, final, unscored)
    if (progress["done_units"] < progress["total_units"]
            or any(c["status"] != "done" for c in selected)):
        cov["eval_status"] = "partial"
    common = {
        "run_ids": keys,
        "pairing": {"paired": paired, "of": group["session_count"]},
        "has_human": False,
        "combos": [{field: c.get(field) for field in (
            "combo_key", "label", "engine", "engine_version", "status", "failed_units",
            "model", "tier", "effort")} for c in selected],
        "coverage": cov,
        "session_labels": {s["session_id"]: s["dataset_session_id"] for s in group["sessions"]},
        "excluded": excluded(final, unscored),
    }
    return DetectionData(
        CompareProjection(group, {}, (), tuple(cells)), selected, keys, session_ids, cells, correct,
        {c["combo_key"]: c["litellm_id"] for c in selected}, loader.prices,
        operational(cells, selected, loader.prices, unscored), common,
        loader.source.dataset_info(group.get("dataset_id")))
