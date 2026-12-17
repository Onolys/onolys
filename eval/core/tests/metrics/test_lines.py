"""Line alignment, presence P/R/F1 and multi-label confusion cells (pure)."""
import pytest

from onolys_eval.metrics.lines import (
    NO_LINE_OUTPUT,
    LineSession,
    compute_line_metrics,
    confusion_cells,
    turn_agreement,
)
from onolys_eval.summary.gold_view import GoldProjection, LineLabel
from onolys_eval.summary.projections import ParsedRun, TurnView

L = ("question", "sr", "cr", "gi")


def turns(n):  # odd turns are clinician
    return tuple(TurnView(f"t{i}", "A" if i % 2 else "B", bool(i % 2), f"x{i}", None, None)
                 for i in range(1, n + 1))


def human(rows):
    return GoldProjection(None, {}, {}, None, None if rows is None else tuple(
        LineLabel(t, tuple(c), None) for t, c in rows.items()))


def run(rows, engine="miti"):
    return ParsedRun(engine, "ok", None, turn_codes={t: frozenset(c) for t, c in rows.items()},
                     has_lines=engine == "miti")


def sess(sid, h, t, **combos):
    return LineSession(sid, h, t, combos)


def test_confusion_counts_multi_label_lines_and_masks_codes():
    h = human({"t1": ["question"], "t3": ["sr"], "t5": ["cr", "affirm"], "t7": [], "t9": ["gi"],
               "t2": ["question"]})  # t2 is a client turn: not aligned
    r = run({"t1": ["question"], "t3": ["cr"], "t5": ["cr", "sr"], "t7": ["question", "gi"],
             "t9": ["persuade"]})  # persuade masked -> none
    m = compute_line_metrics([sess("s", h, turns(10), A=[r])], ["A"], L)
    c = m.combos["A"]
    assert m.missing is None and m.codes_labeled == L
    assert c.aligned == 5
    assert c.confusion == {
        "question": {"question": 1}, "sr": {"cr": 1},
        "cr": {"cr": 1, "sr": 1},  # t5: human {cr} (affirm masked), combo {cr, sr}
        "none": {"question": 1, "gi": 1},  # t7: human none, combo {question, gi}
        "gi": {"none": 1}}  # t9: persuade masked on the combo side
    assert not hasattr(c, "multi")
    # t5: human {cr} after masking affirm, combo {cr, sr}: not exact
    assert c.line_accuracy == pytest.approx(1 / 5)


@pytest.mark.parametrize(("gold", "pred", "cells"), [
    (["question"], ["cr", "question"], {("question", "question"): 1, ("question", "cr"): 1}),
    (["question", "cr"], ["question", "cr"], {("question", "question"): 1, ("cr", "cr"): 1}),
    (["sr"], ["cr", "gi"], {("sr", "cr"): 0.5, ("sr", "gi"): 0.5}),
    (["sr", "cr"], ["gi"], {("sr", "gi"): 1, ("cr", "gi"): 1}),
    (["sr", "cr"], ["cr", "gi"], {("cr", "cr"): 1, ("sr", "gi"): 1}),
    (["sr", "cr"], [], {("sr", "none"): 1, ("cr", "none"): 1}),
    ([], ["sr", "cr"], {("none", "sr"): 1, ("none", "cr"): 1}),
    (["sr", "cr"], ["question", "gi", "affirm"], {
        ("sr", "question"): 1 / 3, ("sr", "gi"): 1 / 3, ("sr", "affirm"): 1 / 3,
        ("cr", "question"): 1 / 3, ("cr", "gi"): 1 / 3, ("cr", "affirm"): 1 / 3}),
    ([], [], {("none", "none"): 1}),
])
def test_confusion_cells_split_multi_label_lines(gold, pred, cells):
    assert confusion_cells(gold, pred) == pytest.approx(cells)


def test_presence_prf_and_macro_f1_multi_code_turn():
    h = human({"t1": ["cr", "sr"], "t3": ["question"], "t5": []})
    r = run({"t1": ["cr"], "t3": ["question"], "t5": ["question"]})
    c = compute_line_metrics([sess("s", h, turns(6), A=[r])], ["A"], L).combos["A"]
    cr, sr, q = c.per_code["cr"], c.per_code["sr"], c.per_code["question"]
    assert (cr["p"], cr["r"], cr["f1"]) == (1.0, 1.0, 1.0)
    assert sr["p"] is None and sr["r"] == 0.0 and sr["f1"] == 0.0
    assert q["p"] == 0.5 and q["r"] == 1.0 and q["f1"] == pytest.approx(2 / 3)
    assert c.per_code["gi"]["f1"] is None  # absent both sides
    assert c.macro_f1 == pytest.approx((1.0 + 0.0 + 2 / 3) / 3)


def test_repeats_then_sessions_average():
    h = human({"t1": ["question"], "t3": ["question"]})
    good, bad = run({"t1": ["question"], "t3": ["question"]}), run({"t1": ["question"]})
    s1 = sess("s1", h, turns(4), A=[good, bad])  # accuracy 1.0, 0.5 -> 0.75
    s2 = sess("s2", h, turns(4), A=[bad])  # 0.5
    c = compute_line_metrics([s1, s2], ["A"], L).combos["A"]
    assert c.line_accuracy == pytest.approx((0.75 + 0.5) / 2)
    assert c.aligned == 4 and c.repeats == 2 and c.sessions == 2


def test_oneshot_lane_and_missing_human_hlqc_phac():
    h = human({"t1": ["question"]})
    m = compute_line_metrics([sess("s", h, turns(2), O=[run({}, "oneshot-single")])], ["O"], L)
    assert m.combos["O"].lane == NO_LINE_OUTPUT == "no line-level output"
    assert m.combos["O"].per_code == {} and m.combos["O"].line_accuracy is None
    none = compute_line_metrics([sess("s", human(None), turns(2), A=[run({})])], ["A"], ())
    assert none.missing == "human" and none.combos == {}


def test_dataset_notes_and_agreement():
    h = human({"t1": ["question"]})
    s = [sess("s", h, turns(2), A=[run({"t1": ["question"]})])]
    assert compute_line_metrics(s, ["A"], L, ["a note"]).dataset_notes == ["a note"]
    assert compute_line_metrics(s, ["A"], L).dataset_notes == []
    rs = [run({"t1": ["question"]}), run({"t1": ["sr"]}), run({})]
    assert turn_agreement({"question"}, rs, "t1", L) == {"k": 1, "r": 3}


def _data(line_sessions, keys):
    from types import SimpleNamespace
    result = compute_line_metrics(line_sessions, keys, L)
    return SimpleNamespace(keys=keys, line_result=result)


def test_registered_line_metrics_rows_best_and_na_reasons():
    from onolys_eval.metrics.registry import run_metric
    h = human({"t1": ["question"], "t3": ["sr"]})
    good = run({"t1": ["question"], "t3": ["sr"]})
    bad = run({"t1": ["cr"], "t3": ["cr"]})
    data = _data([sess("s", h, turns(4), good=[good], bad=[bad], none=[run({}, "oneshot")])],
                 ["good", "bad", "none"])
    rows = {r.combo: r for r in run_metric("line_accuracy", data, data.keys).rows}
    assert rows["good"].value == 1.0 and rows["good"].best and rows["good"].n == 1
    assert rows["bad"].value == 0.0 and not rows["bad"].best
    assert rows["none"].na == {"reason": NO_LINE_OUTPUT} and rows["none"].n == 0
    assert run_metric("macro_f1", data, data.keys).rows[0].value == pytest.approx(
        compute_line_metrics([sess("s", h, turns(4), good=[good])], ["good"], L)
        .combos["good"].macro_f1)


def test_registered_line_metrics_without_human_labels():
    from onolys_eval.metrics.registry import run_metric
    data = _data([sess("s", human(None), turns(4), a=[run({})])], ["a"])
    (row,) = run_metric("macro_f1", data, data.keys).rows
    assert row.value is None and row.na == {"reason": "no human line labels"}


def test_registered_line_detail_carries_scores_and_notes():
    from onolys_eval.metrics.registry import MetricResult, run_metric
    h = human({"t1": ["question"]})
    source = _data([sess("s", h, turns(2), a=[run({"t1": ["question"]})])], ["a"])
    source.line_result.dataset_notes = ["Dataset note"]
    result = run_metric("line_detail", source, ["a"])
    assert isinstance(result, MetricResult)
    assert result.notes == ["Dataset note"]
    [row] = result.rows
    assert (row.combo, row.value, row.n, row.repeats, row.na) == ("a", 1, 1, 1, None)
    assert row.extra == {
        "lane": None, "aligned": 1, "per_code": source.line_result.combos["a"].per_code,
        "macro_f1": 1, "confusion": {"question": {"question": 1}},
        "codes_labeled": list(L), "missing": None,
    }


@pytest.mark.parametrize("engine", ["oneshot-single", "oneshot-split"])
def test_oneshot_supports_lines_and_is_scored_by_line_metrics(engine):
    """A oneshot run's saved per-turn codes are scored like any other line output."""
    from onolys_eval.constants import supports_lines
    from onolys_eval.metrics.line_drilldown import turn_lane
    assert supports_lines(engine)
    r = ParsedRun(engine, "ok", None, turn_codes={"t1": frozenset({"question"})}, has_lines=True)
    h = human({"t1": ["question"]})
    m = compute_line_metrics([sess("s", h, turns(2), O=[r])], ["O"], L)
    assert m.combos["O"].lane is None and m.combos["O"].line_accuracy == 1
    lane = turn_lane(h.utterance_codes[0], {"question": 1}, [r], engine, "t1")
    assert lane["missing"] is None and lane["codes"] == [["question"]]
