"""Aggregate over runs: mean/min/max/values and the representative run."""

import pytest

from onolys_engine.implementation.scoring.aggregate import aggregate, representative_run
from onolys_engine.implementation.scoring.result import GlobalScore, Reference, RunResult, Summary

pytestmark = pytest.mark.unit


def runs_of(counts, scores, summaries=None):
    return [
        RunResult(
            run_index=i, instances=[], counts={"a": a},
            globals={"g1": GlobalScore(score=g, source="model", raw_score=g, reason="r", evidence=[])},
            summaries=summaries[i] if summaries else {}, warnings=[],
        )
        for i, (a, g) in enumerate(zip(counts, scores, strict=True))
    ]


def test_representative_run_is_closest_to_the_mean():
    assert aggregate(runs_of([0, 4, 5], [3, 3, 3]), []).representative_run == 1
    assert aggregate(runs_of([2, 2, 2], [1, 3, 5]), []).representative_run == 1
    assert aggregate(runs_of([1, 3], [3, 3]), []).representative_run == 0  # tie: lowest index


def test_dimensions_are_scaled_so_counts_and_scores_weigh_alike():
    # counts range 0..100 and scores 1..5: the score disagreement must still matter
    assert representative_run(runs_of([0, 50, 100], [1, 5, 5])) in (0, 1, 2)


def test_stats_per_item_in_run_order():
    agg = aggregate(runs_of([1, 3], [2, 4]), [])
    c, g = agg.counts["a"], agg.globals["g1"]
    assert (c.mean, c.min, c.max, c.values) == (2.0, 1.0, 3.0, [1.0, 3.0])
    assert (g.mean, g.min, g.max) == (3.0, 2.0, 4.0)


def test_a_single_run_aggregates_to_itself():
    agg = aggregate(runs_of([4], [3]), [])
    s = agg.counts["a"]
    assert s.mean == s.min == s.max == 4 and s.values == [4.0] and agg.representative_run == 0


def test_summaries_use_known_values_and_label_the_mean():
    ref = Reference(fair=1.0, good=2.0)
    summaries = [
        {"s": Summary(value=2.0, label="good", reference=ref)},
        {"s": Summary(value=None, label=None, reference=ref)},
        {"s": Summary(value=1.0, label="fair", reference=ref)},
    ]
    agg = aggregate(runs_of([1, 1, 1], [3, 3, 3], summaries), [{"id": "s", "format": "0.0"}])
    s = agg.summaries["s"]
    assert s.values == [2.0, None, 1.0] and s.mean == 1.5 and (s.min, s.max) == (1.0, 2.0)
    assert s.label == "fair" and s.reference == ref


def test_summary_unknown_in_every_run_stays_unknown():
    summaries = [{"s": Summary(value=None, label=None, reference=None)}] * 2
    s = aggregate(runs_of([1, 2], [3, 3], summaries), []).summaries["s"]
    assert s.mean is None and s.min is None and s.label is None


def test_no_runs_is_an_error():
    with pytest.raises(ValueError):
        aggregate([], [])
