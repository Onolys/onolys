"""Clinician-detection metrics: accuracy, the per-session right/wrong grid and cost.

Pure. `data` carries: `keys` (combo keys), `session_ids` (selected sessions), `cells` (cells of
the detection run), `correct` ({(sid, combo_key, repeat): bool} read from each done cell's
`detection.v1` report) and `models` ({combo_key: litellm id}). Only the final
attempt of a cell counts; a cell that is not `done` (failed, cancelled, unfinished) or has no
stored verdict is n/a: never wrong, never scored.
"""
from collections.abc import Mapping, Sequence
from typing import Any

from .operations import cost_for_cells, final_attempts
from .registry import MetricResult, Row, metric

NO_SCORED = "no scored repeats"


def _by_combo_session(data) -> dict[str, dict[str, list[Mapping[str, Any]]]]:
    """Final-attempt cells grouped as {combo_key: {sid: [cells]}}."""
    grouped: dict[str, dict[str, list[Mapping[str, Any]]]] = {}
    for c in final_attempts(data.cells):
        grouped.setdefault(c["combo_key"], {}).setdefault(c["sid"], []).append(c)
    return grouped


def _verdicts(data, key: str, cells: Sequence[Mapping[str, Any]]) -> list[bool]:
    """Stored correctness of the done repeats; failed or verdict-less cells are skipped."""
    return [data.correct[(c["sid"], key, c["repeat"])] for c in cells
            if c["status"] == "done" and (c["sid"], key, c["repeat"]) in data.correct]


@metric("clinician_detection_accuracy", better="higher")
def clinician_detection_accuracy(data, combos: Sequence[str], **opts) -> MetricResult:
    """Per session the share of scored repeats that are correct; mean over sessions."""
    grouped = _by_combo_session(data)
    selected = len(data.session_ids)
    rows = []
    for key in combos:
        shares, repeats = [], 0
        for sid in data.session_ids:
            verdicts = _verdicts(data, key, grouped.get(key, {}).get(sid, ()))
            if verdicts:
                shares.append(sum(verdicts) / len(verdicts))
                repeats = max(repeats, len(verdicts))
        value = sum(shares) / len(shares) if shares else None
        rows.append(Row("clinician_detection_accuracy", key, value=value, n=len(shares),
                        of=selected, repeats=repeats,
                        na=None if value is not None else {"reason": NO_SCORED}))
    return MetricResult(rows)


@metric("detection_item", better=None)
def detection_item(data, combos: Sequence[str], **opts) -> MetricResult:
    """Per session and combo: correct repeats (`value`) out of scored (`n`) and run (`of`)."""
    grouped = _by_combo_session(data)
    rows = []
    for sid in data.session_ids:
        for key in combos:
            cells = grouped.get(key, {}).get(sid, ())
            verdicts = _verdicts(data, key, cells)
            rows.append(Row("detection_item", key, session=sid,
                            value=sum(verdicts) if verdicts else None, n=len(verdicts),
                            of=len(cells), repeats=len(cells),
                            na=None if verdicts else {"reason": NO_SCORED}))
    return MetricResult(rows)


def _cost_row(key: str, session: str | None, cell: dict) -> Row:
    """Show the saved cost as a per-session or total detection metric."""
    return Row("detection_cost", key, session=session, value=cell["total_usd"], n=cell["n"],
               na=cell["na"])


@metric("detection_cost", better="lower")
def detection_cost(data, combos: Sequence[str], *, by_session: bool | None = None,
                   **opts) -> MetricResult:
    """Show saved costs per session, in total, or both."""
    grouped = _by_combo_session(data) if by_session is not False else {}
    rows = []
    for key in combos:
        mine = grouped.get(key, {})
        if by_session is not False:
            for sid in data.session_ids:
                cost = cost_for_cells(mine.get(sid, ()), data.models[key], include_cancelled=True)
                rows.append(_cost_row(key, sid, cost))
        if by_session is not True:
            rows.append(_cost_row(key, None, data.ops[key]["cost"]))
    return MetricResult(rows)
