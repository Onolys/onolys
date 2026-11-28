"""Volley building: uninterrupted subject speech with facilitative input kept inside."""

import json

import pytest
import yaml
from helpers.builders import role_turns
from helpers.demo import make_state

from onolys_engine.constants import EVALUATIONS_DIR
from onolys_engine.steps.prepare import mark_roles
from onolys_engine.steps.segment import build_volleys, volleys
from onolys_engine.transcript import Transcript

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
    assert vs[1].context_before["client_turns"] == ["mm-hm", "long reply here"]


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
    assert vs[1].context_before["client_turns"] == ["mm-hm", "a longer reply here"]


def test_consecutive_subject_turns_stay_one_volley():
    vs = vols([("A", "a"), ("A", "b"), ("B", "c")], break_on=[])
    assert len(vs) == 1 and len(vs[0].turns) == 2


def test_context_holds_only_recent_client_turns_and_the_previous_clinician_volley():
    previous = " ".join(f"word{i}" for i in range(125))
    spec = [("A", previous), ("B", "a substantive client reply"), ("A", "Next one.")]
    vs = vols(spec)
    assert vs[1].context_before["client_turns"] == ["a substantive client reply"]
    assert vs[1].context_before["previous_clinician_volley"] == " ".join(
        f"word{i}" for i in range(25, 125)
    )


def test_oversized_client_context_is_trimmed_to_the_latest_words():
    old, new = "old " * 70, " ".join(f"w{i}" for i in range(160))
    vs = vols([("B", old), ("B", new), ("A", "Clinician speaks.")])
    assert vs[0].context_before["client_turns"] == [" ".join(f"w{i}" for i in range(10, 160))]


def test_volleys_step_writes_state(tmp_path):
    state = make_state(tmp_path)
    state.turns = role_turns([("A", "hello there"), ("B", "a long enough reply"), ("A", "more")])
    state = volleys(state, min_other_words=3, min_other_chars=6, break_on=BREAK)
    assert [v.id for v in state.volleys] == ["v1", "v2"]
