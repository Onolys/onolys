"""Rules and counts: "code decides" after the model proposes."""

import pytest
from helpers.builders import inst

from onolys_engine.implementation.core.protocol import load_protocol
from onolys_engine.implementation.scoring.counts import (
    apply_protocol_rules,
    apply_rules,
    count_instances,
    merge_codes,
)
from onolys_engine.implementation.scoring.formulas import compute_summaries

pytestmark = pytest.mark.unit

MITI_RULES = [
    {"kind": "one_code_per_utterance"},
    {"kind": "max_per_unit", "unit": "volley", "code": "any", "n": 1},
    {"kind": "exclusive_group", "unit": "volley", "codes": ["sr", "cr"], "precedence": ["cr", "sr"]},
]


def by_id(res):
    return {x.id: x for x in res}


def test_two_gi_in_a_volley_one_counted():
    r = by_id(apply_rules([inst(1, "gi", turn="t1"), inst(2, "gi", turn="t2")], MITI_RULES))
    assert r["i1"].counted and not r["i1"].uncounted_reason
    assert not r["i2"].counted and r["i2"].uncounted_reason == "duplicate_in_volley"


def test_same_code_in_different_volleys_both_counted():
    res = apply_rules([inst(1, "gi", "v1", "t1"), inst(2, "gi", "v2", "t2")], MITI_RULES)
    assert all(x.counted for x in res)


def test_sr_and_cr_cr_counted_sr_superseded():
    r = by_id(apply_rules([inst(1, "sr", turn="t1"), inst(2, "cr", turn="t2")], MITI_RULES))
    assert r["i2"].counted
    assert not r["i1"].counted and r["i1"].uncounted_reason == "superseded_by_cr"


def test_cr_first_then_sr_still_cr_wins():
    r = by_id(apply_rules([inst(1, "cr", turn="t1"), inst(2, "sr", turn="t2")], MITI_RULES))
    assert r["i1"].counted and r["i2"].uncounted_reason == "superseded_by_cr"


def test_exclusive_group_without_precedence_first_in_text_order_wins():
    rules = [{"kind": "exclusive_group", "unit": "volley", "codes": ["a", "b"]}]
    r = by_id(apply_rules([inst(1, "b", turn="t1"), inst(2, "a", turn="t2")], rules))
    assert r["i1"].counted and r["i2"].uncounted_reason == "superseded_by_b"


def test_one_code_per_utterance():
    r = by_id(apply_rules([inst(1, "a"), inst(2, "b")], [{"kind": "one_code_per_utterance"}]))
    assert r["i1"].counted
    assert not r["i2"].counted and r["i2"].uncounted_reason == "second_code_on_utterance"


def test_max_per_unit_specific_code_n2():
    rules = [{"kind": "max_per_unit", "unit": "volley", "code": "a", "n": 2}]
    src = [inst(1, "a", turn="t1"), inst(2, "a", turn="t2"), inst(3, "a", turn="t3"),
           inst(4, "b", turn="t4")]
    assert [x.counted for x in apply_rules(src, rules)] == [True, True, False, True]


def test_unknown_rule_kind_is_rejected():
    with pytest.raises(ValueError, match="unknown rule kind"):
        apply_rules([inst(1, "a")], [{"kind": "nope"}])


def test_null_code_untouched_and_input_not_mutated():
    src = [inst(1, None), inst(2, "gi", turn="t2"), inst(3, "gi", turn="t3")]
    res = apply_rules(src, MITI_RULES)
    assert res[0].counted and res[0].code is None
    assert all(x.counted for x in src)  # input untouched


def test_already_uncounted_keeps_reason_and_does_not_block_others():
    first = inst(1, "gi", turn="t1").model_copy(update={"counted": False, "uncounted_reason": "x"})
    res = apply_rules([first, inst(2, "gi", turn="t2")], MITI_RULES)
    assert res[0].uncounted_reason == "x" and res[1].counted


def test_counts_over_counted_only_with_zeros():
    res = apply_rules(
        [inst(1, "gi", turn="t1"), inst(2, "gi", turn="t2"), inst(3, "sr", "v2", "t3")], MITI_RULES
    )
    assert count_instances(res, ["gi", "sr", "cr"]) == {"gi": 1, "sr": 1, "cr": 0}


def test_summaries_formula_label_and_div_by_zero():
    spec = [
        {"id": "pct", "label": "P", "expr": "cr/(sr+cr)", "reference": {"fair": 0.4, "good": 0.5}},
        {"id": "tot", "label": "T", "expr": "a+b"},
        {"id": "tech", "label": "G", "expr": "(g1+g2)/2", "reference": {"fair": 3, "good": 4}},
    ]
    out = compute_summaries(spec, {"cr": 1, "sr": 1, "a": 2, "b": 1}, {"g1": 5, "g2": 3})
    assert out["pct"].value == 0.5 and out["pct"].label == "good"
    assert out["pct"].reference.fair == 0.4
    assert out["tot"].value == 3 and out["tot"].label is None and out["tot"].reference is None
    assert out["tech"].value == 4 and out["tech"].label == "good"
    zero = compute_summaries(spec, {"cr": 0, "sr": 0, "a": 0, "b": 0}, {})
    assert zero["pct"].value is None and zero["pct"].label is None
    assert zero["tech"].value is None  # globals missing -> null
    assert zero["tot"].value == 0


def test_label_below_fair_and_fair():
    ref = {"fair": 1, "good": 2, "direction": "higher_better"}
    spec = [{"id": "x", "label": "X", "expr": "a", "reference": ref}]
    assert compute_summaries(spec, {"a": 0}, {})["x"].label == "below_fair"
    assert compute_summaries(spec, {"a": 1}, {})["x"].label == "fair"


# --- the MITI 4.2.1 protocol end to end ---------------------------------------------------


@pytest.fixture(scope="module")
def miti():
    return load_protocol("miti-4.2.1").data


def score(data, instances, globals_):
    final = apply_rules(instances, data["rules"])
    ids = [i["id"] for i in data["items"] if i["kind"] == "count"]
    counts = count_instances(final, ids)
    return final, counts, compute_summaries(data["summaries"], counts, globals_)


def test_miti_protocol_end_to_end(miti):
    src = [
        inst(1, "gi", "v1", "t1"), inst(2, "gi", "v1", "t2"),
        inst(3, "sr", "v2", "t3"), inst(4, "cr", "v2", "t4"),
        inst(5, "question", "v3", "t5"), inst(6, "sr", "v4", "t6"),
    ]
    res, counts, summaries = score(miti, src, {"cct": 4, "sst": 4, "partnership": 3, "empathy": 4})
    r = by_id(res)
    assert r["i2"].uncounted_reason == "duplicate_in_volley"
    assert r["i3"].uncounted_reason == "superseded_by_cr"
    assert counts["gi"] == 1 and counts["cr"] == 1 and counts["sr"] == 1 and counts["question"] == 1
    assert set(counts) == {i["id"] for i in miti["items"] if i["kind"] == "count"}
    assert summaries["pct_cr"].value == 0.5 and summaries["pct_cr"].label == "good"
    assert summaries["technical"].value == 4 and summaries["technical"].label == "good"
    assert summaries["relational"].value == 3.5 and summaries["relational"].label == "fair"
    assert summaries["reflection_question_ratio"].value == 2.0
    assert summaries["total_mia"].value == 0 and summaries["total_mia"].label is None


def test_miti_summaries_are_empty_of_values_without_globals_or_codes(miti):
    _, counts, summaries = score(miti, [], {})
    assert all(v == 0 for v in counts.values())
    assert summaries["pct_cr"].value is None and summaries["technical"].value is None


@pytest.mark.parametrize("permission_first", [False, True])
def test_miti_has_one_persuasion_slot_and_at_most_eight_codes(miti, permission_first):
    # Distinct utterances exercise volley precedence in either text order.
    persuasion = (
        ["persuade_permission", "persuade"] if permission_first else ["persuade", "persuade_permission"]
    )
    codes = persuasion + ["gi", "question", "sr", "cr", "affirm", "seek_collab",
                          "emphasize_autonomy", "confront"]
    final, counts, summaries = score(
        miti, [inst(i, code, turn=f"t{i}") for i, code in enumerate(codes)], {}
    )
    loser = next(i for i in final if i.code == "persuade")
    assert not loser.counted and loser.uncounted_reason == "superseded_by_persuade_permission"
    assert counts["persuade_permission"] == 1 and counts["persuade"] == 0
    assert summaries["total_mina"].value == counts["confront"] == 1
    assert sum(i.counted and i.code is not None for i in final) == 8


def test_miti_persuasion_in_separate_volleys_is_not_superseded(miti):
    final, counts, summaries = score(
        miti,
        [inst(1, "persuade", volley="v1"), inst(2, "persuade_permission", volley="v2", turn="t2")],
        {},
    )
    assert all(i.counted for i in final)
    assert counts["persuade"] == counts["persuade_permission"] == 1
    assert summaries["total_mina"].value == 1


def test_merge_codes_once_per_code_per_volley():
    res = by_id(merge_codes([inst(1, "gi", turn="t1"), inst(2, "gi", turn="t2"),
                             inst(3, "gi", "v2", "t3")]))
    assert res["i1"].counted and res["i3"].counted
    assert res["i2"].uncounted_reason == "duplicate_in_volley"


def test_merge_codes_cr_beats_sr():
    res = by_id(merge_codes([inst(1, "sr", turn="t1"), inst(2, "cr", turn="t2")]))
    assert res["i2"].counted and res["i1"].uncounted_reason == "superseded_by_cr"


def test_merge_codes_one_persuasion_slot_permission_wins():
    res = by_id(merge_codes([inst(1, "persuade", turn="t1"),
                             inst(2, "persuade_permission", turn="t2")]))
    assert res["i2"].counted and res["i1"].uncounted_reason == "superseded_by_persuade_permission"


def test_merge_codes_keeps_two_codes_on_one_utterance():
    """Gold turns can hold several codes with no real offsets: only the volley rules apply."""
    res = by_id(merge_codes([inst(1, "gi", turn="t1"), inst(2, "affirm", turn="t1")]))
    assert res["i1"].counted and res["i2"].counted


def test_merge_codes_default_rules_come_from_the_miti_pipeline_protocol():
    from onolys_engine.implementation.core.loader import load_pipeline
    from onolys_engine.implementation.utils.constants import EVALUATIONS_DIR, MITI_EVALUATION

    name = load_pipeline(EVALUATIONS_DIR / MITI_EVALUATION).protocol
    rules = load_protocol(name).data["rules"]
    instances = [inst(1, "sr", turn="t1"), inst(2, "cr", turn="t2"), inst(3, "gi", turn="t3"),
                 inst(4, "gi", turn="t4")]
    volley_only = [r for r in rules if r.get("unit") == "volley"]
    assert [i.model_dump() for i in merge_codes(instances)] == [
        i.model_dump() for i in apply_rules(instances, volley_only)
    ]


def test_apply_protocol_rules_still_applies_one_code_per_utterance():
    rules = load_protocol("miti-4.2.1").data["rules"]
    res = by_id(apply_protocol_rules([inst(1, "gi", turn="t1"), inst(2, "affirm", turn="t1")], rules))
    assert res["i2"].uncounted_reason == "second_code_on_utterance"


def test_rule_kinds_are_registered_by_name():
    from onolys_engine.implementation.scoring.counts import RULES

    assert set(RULES) == {"one_code_per_utterance", "max_per_unit", "exclusive_group"}


def test_a_registered_rule_kind_applies_and_an_unknown_one_is_rejected():
    from onolys_engine.implementation.scoring import counts

    @counts.rule_kind("toy_drop_gi")
    def drop_gi(instances, rule):
        for i in instances:
            if i.code == "gi":
                counts._down(i, "toy")

    try:
        out = apply_rules([inst(1, "gi", turn="t1")], [{"kind": "toy_drop_gi"}])
        assert out[0].uncounted_reason == "toy"
    finally:
        del counts.RULES["toy_drop_gi"]
    with pytest.raises(ValueError, match="unknown rule kind: toy_drop_gi"):
        apply_rules([inst(1, "gi", turn="t1")], [{"kind": "toy_drop_gi"}])
