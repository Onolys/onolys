"""Clinician detection metrics: accuracy, per-item grid and cost, from final-attempt cells."""
from types import SimpleNamespace

import pytest
from onolys_engine import PriceBook

from onolys_eval.metrics import detection  # noqa: F401  (registers the metrics)
from onolys_eval.metrics.registry import METRICS, run_metric

BOOK = PriceBook({"m": {"input_usd_per_million": 2.0, "output_usd_per_million": 4.0}})
USAGE = {"input_tokens": 1_000_000, "output_tokens": 0}


def cell(sid, repeat=1, combo="a", status="done", attempt=0, usage=USAGE):
    return {"sid": sid, "combo_key": combo, "repeat": repeat, "attempt": attempt,
            "status": status, "run_info": {"usage": usage} if usage is not None else None}


def data(cells, correct, sessions=("s1", "s2"), keys=("a",), models=None):
    """`correct` maps (sid, combo, repeat) to the cell's stored `correct` flag."""
    return SimpleNamespace(keys=list(keys), session_ids=list(sessions), cells=cells,
                           correct=correct, prices=BOOK,
                           models=models or dict.fromkeys(keys, "m"))


def rows(metric_id, d):
    return run_metric(metric_id, d, d.keys).rows


def test_accuracy_is_per_session_share_then_equal_session_mean():
    cells = [cell("s1", 1), cell("s1", 2), cell("s1", 3), cell("s2", 1)]
    d = data(cells, {("s1", "a", 1): True, ("s1", "a", 2): False, ("s1", "a", 3): False,
                     ("s2", "a", 1): True})
    (row,) = rows("clinician_detection_accuracy", d)
    assert row.value == pytest.approx((1 / 3 + 1) / 2)  # not 2/4 pooled
    assert (row.n, row.of, row.repeats) == (2, 2, 3) and row.na is None


def test_failed_cell_is_na_not_wrong():
    cells = [cell("s1", 1), cell("s1", 2, status="failed"), cell("s2", 1, status="failed")]
    d = data(cells, {("s1", "a", 1): True})
    (row,) = rows("clinician_detection_accuracy", d)
    assert row.value == 1.0 and (row.n, row.of) == (1, 2)  # s2 unscored, s1's failure not 0
    (s1,) = [r for r in rows("detection_item", d) if r.session == "s1"]
    assert (s1.value, s1.n, s1.of) == (1, 1, 2)
    (s2,) = [r for r in rows("detection_item", d) if r.session == "s2"]
    assert s2.value is None and s2.na and s2.n == 0 and s2.of == 1


def test_only_final_attempt_counts():
    cells = [cell("s1", attempt=0), cell("s1", attempt=1)]
    d = data(cells, {("s1", "a", 1): True}, sessions=("s1",))
    (row,) = rows("clinician_detection_accuracy", d)
    assert row.value == 1.0 and row.n == 1


def test_no_scored_sessions_is_na():
    d = data([cell("s1", status="failed")], {}, sessions=("s1",))
    (row,) = rows("clinician_detection_accuracy", d)
    assert row.value is None and row.na and row.n == 0 and row.of == 1 and not row.best


def test_item_rows_per_session_and_combo_count_correct_of_repeats():
    cells = [cell("s1", 1), cell("s1", 2), cell("s1", 1, combo="b")]
    d = data(cells, {("s1", "a", 1): True, ("s1", "a", 2): True, ("s1", "b", 1): False},
             sessions=("s1",), keys=("a", "b"))
    got = {(r.session, r.combo): (r.value, r.n, r.of) for r in rows("detection_item", d)}
    assert got == {("s1", "a"): (2, 2, 2), ("s1", "b"): (0, 1, 1)}


def test_best_marked_higher_accuracy():
    cells = [cell("s1", combo="a"), cell("s1", combo="b")]
    d = data(cells, {("s1", "a", 1): True, ("s1", "b", 1): False}, sessions=("s1",),
             keys=("a", "b"))
    best = {r.combo: r.best for r in rows("clinician_detection_accuracy", d)}
    assert best == {"a": True, "b": False}


def test_cost_per_session_and_total_from_usage():
    cells = [cell("s1", 1), cell("s1", 2, status="failed"), cell("s2", 1)]
    d = data(cells, {})
    got = {r.session: r for r in rows("detection_cost", d)}
    assert got["s1"].value == pytest.approx(4.0) and got["s2"].value == pytest.approx(2.0)
    assert got[None].value == pytest.approx(6.0) and got[None].n == 3  # failed run still cost


def test_unpriced_cost_is_na_not_zero():
    d = data([cell("s1"), cell("s2")], {}, models={"a": "unpriced/model"})
    for r in rows("detection_cost", d):
        assert r.value is None and r.na


def test_missing_usage_is_na():
    d = data([cell("s1", usage=None)], {}, sessions=("s1",))
    assert all(r.value is None and r.na for r in rows("detection_cost", d))


def test_registry_ids_unique_and_directions():
    ids = ["clinician_detection_accuracy", "detection_item", "detection_cost"]
    assert [METRICS[i].better for i in ids] == ["higher", "higher", "lower"]
    with pytest.raises(ValueError, match="duplicate"):
        from onolys_eval.metrics.registry import metric
        metric("detection_cost", better="lower")(lambda d, c: None)
