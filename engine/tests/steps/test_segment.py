"""Volley building: uninterrupted subject speech with facilitative input kept inside."""

import json

import pytest
import yaml
from helpers.builders import role_turns
from helpers.demo import make_state

from onolys_engine.constants import EVALUATIONS_DIR
from onolys_engine.steps.prepare import mark_roles
from onolys_engine.steps.segment import build_volleys, volleys
from onolys_engine.transcript_v1 import Transcript

pytestmark = pytest.mark.unit

BREAK = ["question"]


def vols(spec, words=3, chars=6, break_on=BREAK):
    return build_volleys(role_turns(spec), words, chars, break_on)


def ids(vs):
    return [[t.id for t in v.turns] for v in vs]


def test_facilitative_client_turn_is_preserved_but_not_codable():
    spec = [("A", "one two"), ("B", "mm-hm"), ("A", "three"), ("B", "long reply here"), ("A", "four")]
    vs = vols(spec)
    assert ids(vs) == [["t0", "t2"], ["t4"]]


@pytest.mark.parametrize("client,breaks", [
    ("yeah", False), ("I will", False), ("yeah right good", True), ("I can do that", True),
    ("好的", False), ("一二三四五", False), ("一二三四五六", True),
    ("一 二 三 四 五", False), ("一 二 三 四 五 六", True),
    ("あいうえお", False), ("あいうえおか", True),
    ("กขคงจ", False), ("กขคงจฉ", True),
    ("中文ab", False), ("中文ab c", False),
    ("中文中abc", True), ("中文ab cd", False),
    ("中文abcd", False), ("中文ab c d", True),
])
def test_facilitative_size_boundaries(client, breaks):
    vs = vols([("A", "A statement."), ("B", client), ("A", "Another statement.")])
    assert len(vs) == (2 if breaks else 1)


@pytest.mark.parametrize("clinician,breaks", [
    ("What happened?", True), ("どうですか？", True), ("كيف؟", True),
    ('What happened? ”)]  ', True), ("What happened? Go on.", True),
    ("What happened? Please go on.", True),
    ("What happened? Please tell me more.", False),
    ("What happened? This is a longer final statement.", False),
    ("どうですか？一二三四五六", True), ("どうですか？一二三四五六七", False),
])
def test_short_answer_breaks_only_after_direct_question(clinician, breaks):
    vs = vols([("A", clinician), ("B", "yeah"), ("A", "Next.")])
    assert len(vs) == (2 if breaks else 1)


def test_short_answer_does_not_break_without_the_question_rule():
    assert len(vols([("A", "What happened?"), ("B", "yeah"), ("A", "Next.")], break_on=[])) == 1


def test_question_before_multiple_client_turns_breaks():
    vs = vols([("A", "What happened?"), ("B", "yeah"), ("B", "right"), ("A", "Next.")])
    assert ids(vs) == [["t0"], ["t3"]]


def test_hand_fixture_volley_groups():
    fix = EVALUATIONS_DIR / "miti" / "fixtures"
    checked = 0
    for spec in yaml.safe_load((fix / "expected.yaml").read_text())["fixtures"].values():
        if "volleys" not in spec:
            continue
        transcript = Transcript.model_validate(json.loads((fix / spec["transcript"]).read_text()))
        turns, _ = mark_roles(transcript, {"subject": "A", "other": "B"})
        got = build_volleys(turns, 3, 6, BREAK)
        assert len(got) == spec["volleys"]["count"]
        assert ids(got) == spec["volleys"]["turn_ids"]
        checked += 1
    assert checked


def test_min_other_words_knob():
    spec = [("A", "one"), ("B", "mm-hm"), ("A", "two"), ("B", "a longer reply here"), ("A", "three")]
    vs = vols(spec, break_on=[])
    assert ids(vs) == [["t0", "t2"], ["t4"]]


def test_consecutive_subject_turns_stay_one_volley():
    vs = vols([("A", "a"), ("A", "b"), ("B", "c")], break_on=[])
    assert len(vs) == 1 and len(vs[0].turns) == 2


def test_volleys_step_writes_state(tmp_path):
    state = make_state(tmp_path)
    state.turns = role_turns([("A", "hello there"), ("B", "a long enough reply"), ("A", "more")])
    state = volleys(state, min_other_words=3, min_other_chars=6, break_on=BREAK)
    assert [v.id for v in state.volleys] == ["v1", "v2"]


def reflection_state(tmp_path, spec, codes):
    from helpers.builders import inst

    from onolys_engine.protocol import load_protocol

    state = make_state(tmp_path, protocol=load_protocol("miti-4.2.1"))
    state.turns = role_turns(spec)
    state.volleys = build_volleys(state.turns, 3, 6, BREAK)
    state.instances = [
        inst(i, code, turn=tid, start=start, end=end)
        for i, (tid, start, end, code) in enumerate(codes)
    ]
    return state


def test_reflection_answer_adds_a_counting_slot_and_recomputes_coverage(tmp_path):
    from onolys_engine.steps.score import count, rules
    from onolys_engine.steps.segment import split_on_reflection

    state = reflection_state(tmp_path,
        [("A", "You feel tired."), ("B", "yeah"), ("A", "You want rest.")],
        [("t0", 0, 15, "sr"), ("t2", 0, 14, "sr")])
    original = state.volleys
    original_instances = state.instances
    split_on_reflection(state, group="reflection")
    assert [(v.id, [t.id for t in v.turns]) for v in state.volleys] == [
        ("v1", ["t0"]), ("v1.2", ["t2"])]
    assert [i.volley_id for i in state.instances] == ["v1", "v1.2"]
    assert count(rules(state)).counts["sr"] == 2
    assert state.coverage == {"clinician_words": 6, "covered_words": 6, "residual_words": 0,
                              "volleys": [
                                  {"volley_id": "v1", "clinician_words": 3,
                                   "covered_words": 3, "residual_words": 0},
                                  {"volley_id": "v1.2", "clinician_words": 3,
                                   "covered_words": 3, "residual_words": 0}]}
    assert ids(original) == [["t0", "t2"]]
    assert [i.volley_id for i in original_instances] == ["v1", "v1"]


@pytest.mark.parametrize("codes,expected", [
    ([("t0", 0, 4, "gi"), ("t2", 0, 4, "sr")], [["t0", "t2"]]),
    ([("t0", 0, 4, "sr"), ("t0", 5, 9, "gi"), ("t2", 0, 4, "sr")], [["t0", "t2"]]),
    ([("t0", 5, 9, None), ("t0", 0, 4, "sr"), ("t2", 0, 4, "sr")], [["t0", "t2"]]),
    ([("t0", 5, 9, "cr"), ("t0", 0, 4, "gi"), ("t2", 0, 4, "sr")], [["t0"], ["t2"]]),
    ([("t2", 0, 4, "sr")], [["t0", "t2"]]),
])
def test_only_last_utterance_in_preceding_turn_can_split(tmp_path, codes, expected):
    from onolys_engine.steps.segment import split_on_reflection

    state = reflection_state(tmp_path, [("A", "aaaa bbbb"), ("B", "yeah"), ("A", "cccc")], codes)
    split_on_reflection(state, group="reflection")
    assert ids(state.volleys) == expected


def test_multiple_gaps_use_selected_turn_order_and_keep_consecutive_subjects(tmp_path):
    from onolys_engine.steps.segment import split_on_reflection

    state = reflection_state(tmp_path,
        [("A", "one"), ("A", "two"), ("B", "yeah"), ("B", "right"),
         ("A", "three"), ("B", "yeah"), ("A", "four")],
        [("t0", 0, 3, "cr"), ("t1", 0, 3, "sr"), ("t4", 0, 5, "cr")])
    # IDs are opaque; chronology comes from the selected RoleTurns.
    replacements = {rt.turn.id: rt.turn.model_copy(update={"id": f"z{9-i}"})
                    for i, rt in enumerate(state.turns)}
    from onolys_engine.models.volley import RoleTurn, Volley

    state.turns = [RoleTurn(replacements[rt.turn.id], rt.role) for rt in state.turns]
    state.volleys = [Volley("v7", [replacements[t.id] for t in state.volleys[0].turns])]
    state.instances = [i.model_copy(update={"turn_id": replacements[i.turn_id].id,
                                           "volley_id": "v7"}) for i in state.instances]
    split_on_reflection(state, group="reflection")
    assert [v.id for v in state.volleys] == ["v7", "v7.2", "v7.3"]
    assert ids(state.volleys) == [["z9", "z8"], ["z5"], ["z3"]]
    assert state.coverage["residual_words"] == 1
    assert state.coverage["volleys"][-1] == {
        "volley_id": "v7.3", "clinician_words": 1, "covered_words": 0, "residual_words": 1}


@pytest.mark.parametrize("last_code", [None, "gi"])
def test_reflection_in_an_earlier_turn_does_not_split_later_answer(tmp_path, last_code):
    from onolys_engine.steps.segment import split_on_reflection

    codes = [("t0", 0, 3, "sr"), ("t3", 0, 4, "sr")]
    if last_code is not None:
        codes.append(("t1", 0, 3, last_code))
    state = reflection_state(tmp_path,
        [("A", "one"), ("A", "two"), ("B", "yeah"), ("A", "four")], codes)
    split_on_reflection(state, group="reflection")
    assert ids(state.volleys) == [["t0", "t1", "t3"]]
