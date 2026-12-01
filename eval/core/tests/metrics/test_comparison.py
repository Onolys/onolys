"""Synthetic engine-independent scoring, with no session text or external services."""
import json
from pathlib import Path

import pytest
from onolys_engine import Engine
from onolys_engine.support import evaluate
from pydantic import ValidationError

from onolys_eval.gold import COUNT_IDS, GLOBAL_IDS, compute_summaries
from onolys_eval.metrics.comparison import PartialScores, Scores, compare


def scores(*, counts=None, globals=None):
    return Scores(counts=dict.fromkeys(COUNT_IDS, 0) | (counts or {}),
                  globals=dict.fromkeys(GLOBAL_IDS, 3) | (globals or {}))


def test_compare_signed_absolute_and_json_contract():
    result = compare(scores(counts={"question": 2}),
                     scores(counts={"question": 5}, globals={"cct": 1}))
    assert result["schema"] == "compare.v1"
    assert result["counts"]["question"] == {"gold": 2, "ours": 5, "diff": 3, "abs_diff": 3}
    assert result["globals"]["cct"] == {"gold": 3, "ours": 1, "diff": -2, "abs_diff": 2}
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert any("consensus coder" in note for note in result["notes"])
    assert any("volley" in note and "row" in note for note in result["notes"])


def test_summary_calculation_uses_pack_on_both_sides():
    gold = scores(counts={"question": 2, "sr": 1, "cr": 3})
    ours = scores(counts={"question": 4, "sr": 3, "cr": 1},
                  globals={"cct": 1})
    pack = Engine.load("miti").protocol().data
    result = compare(gold, ours)
    for item in pack["summaries"]:
        for side, value in (("gold", gold), ("ours", ours)):
            expected = evaluate(item["expr"], value.counts | value.globals)
            assert result["summaries"][item["id"]][side] == expected
    assert result["summaries"]["pct_cr"]["diff"] == -.5
    assert result["summaries"]["reflection_question_ratio"]["diff"] == -1


@pytest.mark.parametrize("gold,ours", [
    (scores(), scores(counts={"question": 2, "cr": 1})),
    (scores(counts={"question": 2, "cr": 1}), scores()),
    (scores(), scores()),
])
def test_undefined_summaries_have_no_difference(gold, ours):
    invalid = compare(gold, ours)
    for key in ("pct_cr", "reflection_question_ratio"):
        assert invalid["summaries"][key]["diff"] is None
        assert invalid["summaries"][key]["abs_diff"] is None


@pytest.mark.parametrize("counts,undefined,defined", [
    ({"question": 2}, "pct_cr", "reflection_question_ratio"),
    ({"sr": 1}, "reflection_question_ratio", "pct_cr"),
])
def test_each_zero_denominator_is_skipped_independently(counts, undefined, defined):
    result = compare(scores(counts=counts), scores(counts=counts))
    assert result["summaries"][undefined]["diff"] is None
    assert result["summaries"][defined]["diff"] == 0


def test_metrics_and_shared_summary_helper_do_not_read_files(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("scoring must not read files")
    monkeypatch.setattr(Path, "read_text", forbidden)
    gold = scores(counts={"question": 2, "cr": 1})
    assert compute_summaries(gold.counts, gold.globals)["pct_cr"] == 1
    assert compare(gold, gold)["counts"]["question"]["abs_diff"] == 0


@pytest.mark.parametrize("group,key,value", [
    ("counts", "question", -1), ("counts", "question", True),
    ("counts", "question", float("nan")), ("counts", "question", float("inf")),
    ("counts", "extra", 1),
    ("globals", "cct", 0), ("globals", "cct", 6),
    ("globals", "cct", True),
])
def test_scores_reject_invalid_scores(group, key, value):
    data = scores().model_dump()
    data[group][key] = value
    with pytest.raises(ValidationError):
        Scores(**data)


@pytest.mark.parametrize("group,key", [("counts", "question"), ("globals", "cct")])
def test_scores_require_all_authorable_keys(group, key):
    data = scores().model_dump()
    del data[group][key]
    with pytest.raises(ValidationError):
        Scores(**data)


def test_compare_skips_fields_missing_on_either_side_and_passes_quality_label():
    gold = PartialScores(counts={"question": 2, "cr": None}, globals=None, quality_label="high")
    result = compare(gold, scores(counts={"question": 5, "cr": 1}))
    assert result["quality_label"] == "high"
    assert result["counts"]["question"] == {"gold": 2, "ours": 5, "diff": 3, "abs_diff": 3}
    assert result["counts"]["cr"] == {"gold": None, "ours": 1, "diff": None, "abs_diff": None}
    assert result["counts"]["gi"]["diff"] is None
    assert all(row["diff"] is None for row in result["globals"].values())
    assert all(row["gold"] is None and row["diff"] is None for row in result["summaries"].values())
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_partial_gold_summaries_use_only_present_inputs():
    gold = PartialScores(counts={"cr": 3, "sr": 1}, globals={"cct": 4, "sst": 2})
    result = compare(gold, scores(counts={"cr": 1, "sr": 1}))
    assert result["summaries"]["pct_cr"]["gold"] == .75
    assert result["summaries"]["technical"]["gold"] == 3
    assert result["summaries"]["relational"]["gold"] is None
