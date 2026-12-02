"""The scoring steps over `State`: rules, counts, summaries."""

import pytest
from helpers.builders import inst
from helpers.demo import make_state

from onolys_engine.implementation.steps.score import score

pytestmark = pytest.mark.unit


def test_rules_step_applies_the_protocols_rules(tmp_path):
    state = make_state(tmp_path)
    state.instances = [inst(1, "a", turn="t1"), inst(2, "a", turn="t2"), inst(3, "b", turn="t3"),
                       inst(4, "c", turn="t4")]
    state = score.rules(state)
    got = {i.id: i.uncounted_reason for i in state.instances}
    assert got == {"i1": None, "i2": "duplicate_in_volley", "i3": "superseded_by_c", "i4": None}


def test_exclusive_group_precedence_comes_from_the_protocol(tmp_path):
    state = make_state(tmp_path)
    state.instances = [inst(1, "b", volley="v1", turn="t1"), inst(2, "c", volley="v1", turn="t2")]
    state.ctx.protocol = state.ctx.protocol.model_copy(update={"data": {
        **state.ctx.protocol.data, "rules": [state.ctx.protocol.data["rules"][2]]}})
    state = score.rules(state)
    assert [(i.id, i.counted) for i in state.instances] == [("i1", False), ("i2", True)]
    assert state.instances[0].uncounted_reason == "superseded_by_c"


def test_count_step_lists_every_count_item_with_zeros(tmp_path):
    state = make_state(tmp_path)
    state.instances = [inst(1, "a"), inst(2, "a", counted=False, uncounted_reason="x")]
    assert score.count(state).counts == {"a": 1, "b": 0, "c": 0}


def test_formulas_step_uses_counts_and_final_global_scores(tmp_path):
    from onolys_engine.implementation.scoring.result import GlobalScore

    state = make_state(tmp_path)
    state.counts = {"a": 3, "b": 1, "c": 0}
    state.scores = {"g1": GlobalScore(score=3, source="capped", raw_score=5, reason="r", evidence=[])}
    out = score.formulas(state).summaries["s1"]
    assert out.value == 2.0 and out.label == "good"
