"""Confusion cells use the same aligned codes as the transcript drill-down."""

from types import SimpleNamespace

from onolys_eval.metrics.lines import LineSession
from onolys_eval.metrics.registry import run_metric
from onolys_eval.summary.projections import GoldProjection, LineLabel, ParsedRun, TurnView

from onolys_eval_backend.reports import load_reports


def test_confusion_compares_ordered_pairs_of_available_lanes():
    load_reports()
    gold = GoldProjection(None, {"question": 1, "sr": 1}, {}, None, (
        LineLabel("t1", ("question",), None), LineLabel("t2", ("sr",), None)))
    turns = [TurnView("t1", "P", True, "", None, None), TurnView("t2", "C", False, "", None, None),
             TurnView("t3", "P", True, "", None, None)]
    first = ParsedRun("miti", "ok", None, has_lines=True,
                      turn_codes={"t1": frozenset({"sr", "outside_labels"})})
    second = ParsedRun("miti", "ok", None, has_lines=True,
                       turn_codes={"t1": frozenset({"question", "sr"})})
    third = ParsedRun("miti", "ok", None, has_lines=True,
                      turn_codes={"t1": frozenset({"question"})})
    counts_only = ParsedRun("miti", "ok", None)
    sessions = [
        LineSession("one", gold, turns, {"a": [first, second], "b": [third], "counts": [counts_only]}),
        LineSession("two", gold, turns, {"a": [third]}),
        LineSession("three", GoldProjection(None, {}, {}, None, None), turns[:1],
                    {"a": [third], "b": [first]}),
    ]
    data = SimpleNamespace(line_sessions=sessions, combos=[
        {"combo_key": key, "engine": "miti"} for key in ("a", "b", "counts")])
    result = run_metric("line_confusion", data, ["a", "b", "counts"])
    matrices = {(r.combo, r.item): r.extra["matrix"] for r in result.rows}

    assert len(matrices) == 9
    assert matrices["human", "a"] == {"question": {"question": 1.5, "sr": 1}}
    assert matrices["a", "b"] == {
        "outside_labels": {"question": 0.5}, "sr": {"question": 1},
        "question": {"question": 0.5, "outside_labels": 0.5, "sr": 0.5}, "none": {"none": 1}}
    assert matrices["b", "a"] == {
        "question": {"outside_labels": 0.25, "sr": 0.75, "question": 0.5}, "none": {"none": 1},
        "outside_labels": {"question": 1}, "sr": {"question": 1}}
    assert matrices["a", "a"] == {"sr": {"sr": 1}, "outside_labels": {"outside_labels": 0.5},
                                  "question": {"question": 2.5}, "none": {"none": 2}}
    assert matrices["human", "human"] == {"question": {"question": 2}}
