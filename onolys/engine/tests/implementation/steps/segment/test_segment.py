"""Volley building: uninterrupted subject speech with facilitative input kept inside."""

import itertools
import json
from pathlib import Path

import pytest
import yaml
from helpers.builders import role_turns
from helpers.demo import make_state

from onolys_engine.implementation.core.state import RoleTurn
from onolys_engine.implementation.core.transcript_v1 import Transcript
from onolys_engine.implementation.steps.prepare.prepare import mark_roles
from onolys_engine.implementation.steps.segment.segment import (
    SegmentParams,
    build_volleys,
    parts,
    volleys,
)

pytestmark = pytest.mark.unit

BREAK = ["question"]


def vols(spec, words=3, chars=6, break_on=BREAK):
    return build_volleys(role_turns(spec), SegmentParams(words, chars, break_on))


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
    fix = Path(__file__).resolve().parents[3] / "fixtures" / "miti"
    checked = 0
    for spec in yaml.safe_load((fix / "expected.yaml").read_text())["fixtures"].values():
        if "volleys" not in spec:
            continue
        transcript = Transcript.model_validate(json.loads((fix / spec["transcript"]).read_text()))
        turns, _ = mark_roles(transcript, {"subject": "A", "other": "B"})
        got = build_volleys(turns, SegmentParams(3, 6, BREAK))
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


def test_volleys_step_defaults_are_the_shared_policy_and_overrides_win(tmp_path):
    turns = [("A", "hello there"), ("B", "ok then"), ("A", "more"), ("B", "a long enough reply")]
    state = make_state(tmp_path)
    state.turns = role_turns(turns)
    default = [[t.id for t in v.turns] for v in volleys(state).volleys]
    assert default == [[t.id for t in v.turns] for v in vols(turns)]
    strict = volleys(state, min_other_words=2, min_other_chars=4)
    assert len(strict.volleys) > len(default)


def reflection_state(tmp_path, spec, codes):
    from helpers.builders import inst

    from onolys_engine.implementation.core.protocol import load_protocol

    state = make_state(tmp_path, protocol=load_protocol("miti-4.2.1"))
    state.turns = role_turns(spec)
    state.volleys = build_volleys(state.turns, SegmentParams(3, 6, BREAK))
    state.instances = [
        inst(i, code, turn=tid, start=start, end=end, counted=code is not None)
        for i, (tid, start, end, code) in enumerate(codes)
    ]
    return state


def test_reflection_answer_adds_a_counting_slot(tmp_path):
    from onolys_engine.implementation.steps.score.score import count, rules
    from onolys_engine.implementation.steps.segment.segment import split_on_reflection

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
    assert ids(original) == [["t0", "t2"]]
    assert [i.volley_id for i in original_instances] == ["v1", "v1"]


@pytest.mark.parametrize("codes,expected", [
    ([("t0", 0, 4, "gi"), ("t2", 0, 4, "sr")], [["t0", "t2"]]),
    ([("t0", 0, 4, "sr"), ("t0", 5, 9, "gi"), ("t2", 0, 4, "sr")], [["t0", "t2"]]),
    ([("t0", 5, 9, None), ("t0", 0, 4, "sr"), ("t2", 0, 4, "sr")], [["t0"], ["t2"]]),
    ([("t0", 5, 9, "cr"), ("t0", 0, 4, "gi"), ("t2", 0, 4, "sr")], [["t0"], ["t2"]]),
    ([("t2", 0, 4, "sr")], [["t0", "t2"]]),
])
def test_only_last_coded_utterance_in_preceding_turn_can_split(tmp_path, codes, expected):
    from onolys_engine.implementation.steps.segment.segment import split_on_reflection

    state = reflection_state(tmp_path, [("A", "aaaa bbbb"), ("B", "yeah"), ("A", "cccc")], codes)
    split_on_reflection(state, group="reflection")
    assert ids(state.volleys) == expected


def test_multiple_gaps_use_selected_turn_order_and_keep_consecutive_subjects(tmp_path):
    from onolys_engine.implementation.steps.segment.segment import split_on_reflection

    state = reflection_state(tmp_path,
        [("A", "one"), ("A", "two"), ("B", "yeah"), ("B", "right"),
         ("A", "three"), ("B", "yeah"), ("A", "four")],
        [("t0", 0, 3, "cr"), ("t1", 0, 3, "sr"), ("t4", 0, 5, "cr")])
    # IDs are opaque; chronology comes from the selected RoleTurns.
    replacements = {rt.turn.id: rt.turn.model_copy(update={"id": f"z{9-i}"})
                    for i, rt in enumerate(state.turns)}
    from onolys_engine.implementation.core.state import RoleTurn, Volley

    state.turns = [RoleTurn(replacements[rt.turn.id], rt.role) for rt in state.turns]
    state.volleys = [Volley("v7", [replacements[t.id] for t in state.volleys[0].turns])]
    state.instances = [i.model_copy(update={"turn_id": replacements[i.turn_id].id,
                                           "volley_id": "v7"}) for i in state.instances]
    split_on_reflection(state, group="reflection")
    assert [v.id for v in state.volleys] == ["v7", "v7.2", "v7.3"]
    assert ids(state.volleys) == [["z9", "z8"], ["z5"], ["z3"]]


@pytest.mark.parametrize("last_code", [None, "gi"])
def test_reflection_in_an_earlier_turn_does_not_split_later_answer(tmp_path, last_code):
    from onolys_engine.implementation.steps.segment.segment import split_on_reflection

    codes = [("t0", 0, 3, "sr"), ("t3", 0, 4, "sr")]
    if last_code is not None:
        codes.append(("t1", 0, 3, last_code))
    state = reflection_state(tmp_path,
        [("A", "one"), ("A", "two"), ("B", "yeah"), ("A", "four")], codes)
    split_on_reflection(state, group="reflection")
    assert ids(state.volleys) == [["t0", "t1", "t3"]]


def parts_state(tmp_path, texts, speakers=None):
    speakers = speakers or ["A"] * len(texts)
    transcript = Transcript(turns=[
        {"id": f"t{i}", "speaker": s, "text": t} for i, (s, t) in enumerate(zip(speakers, texts, strict=True))
    ])
    state = make_state(tmp_path, transcript=transcript)
    state.turns = [RoleTurn(t, "subject" if t.speaker == "A" else "other") for t in transcript.turns]
    state = volleys(state, min_other_words=3, min_other_chars=6, break_on=BREAK)
    return parts(state)


def test_parts_split_sentences_clauses_and_dashes(tmp_path):
    text = "Yes. Really? Ok; so: go \u2014 now"
    state = parts_state(tmp_path, [text])
    assert [(p.id, p.start, p.end, p.text) for p in state.parts] == [
        ("p1.1", 0, 4, "Yes."), ("p1.2", 5, 12, "Really?"), ("p1.3", 13, 16, "Ok;"),
        ("p1.4", 17, 20, "so:"), ("p1.5", 21, 25, "go \u2014"), ("p1.6", 26, 29, "now"),
    ]


@pytest.mark.parametrize("text", [
    "It costs 3.5 dollars", "Dr. Lee said", "wait... what", "10:30 today", "That is 1,000.50 total",
    "a well-being plan",
])
def test_parts_do_not_split_inside_numbers_abbreviations_or_words(tmp_path, text):
    assert [p.text for p in parts_state(tmp_path, [text]).parts] == [text]


def test_parts_split_en_dash_spaced_hyphen_and_etc(tmp_path):
    state = parts_state(tmp_path, ["one \u2013 two - three and so on, etc. then more"])
    assert [p.text for p in state.parts] == [
        "one \u2013", "two -", "three and so on, etc.", "then more"
    ]


def test_parts_drop_empty_fragments_and_trim(tmp_path):
    state = parts_state(tmp_path, ["  Yes.   ;  ok  "])
    assert [(p.start, p.end, p.text) for p in state.parts] == [(2, 10, "Yes.   ;"), (12, 14, "ok")]


@pytest.mark.parametrize(("text", "expected"), [
    ("oh! i see", ["oh!", "i see"]),
    ("great! so what", ["great!", "so what"]),
    ("really? yes", ["really?", "yes"]),
    ('He said "stop!" then left', ['He said "stop!"', "then left"]),
    ("fine (really?) ok", ["fine (really?)", "ok"]),
])
def test_parts_cut_after_bang_and_question_whatever_the_next_case(tmp_path, text, expected):
    assert [p.text for p in parts_state(tmp_path, [text]).parts] == expected


def test_parts_merge_punctuation_only_pieces_into_a_neighbour(tmp_path):
    leading = parts_state(tmp_path, ["\u2014 well, yes. ok"]).parts
    assert [p.text for p in leading] == ["\u2014 well, yes.", "ok"]
    lone = parts_state(tmp_path, ["so ; ok"]).parts
    assert [p.text for p in lone] == ["so ;", "ok"]
    assert all(any(c.isalnum() for c in p.text) for p in leading + lone)


def test_parts_tile_the_turn_modulo_whitespace_and_match_text(tmp_path):
    text = "Well, I think so; however: it costs 3.5 dollars. Right? Yes \u2014 sure - fine."
    state = parts_state(tmp_path, [text])
    assert "".join("".join(p.text.split()) for p in state.parts) == "".join(text.split())
    assert all(p.text == text[p.start:p.end] for p in state.parts)
    assert all(a.end <= b.start for a, b in itertools.pairwise(state.parts))


def test_part_ids_use_transcript_position_and_volley_and_are_stable(tmp_path):
    texts = ["Hello there.", "Long client reply right here.", "One. Two."]
    first = parts_state(tmp_path, texts, ["A", "B", "A"])
    second = parts_state(tmp_path, texts, ["A", "B", "A"])
    assert first.parts == second.parts
    assert [(p.id, p.turn_id, p.volley_id) for p in first.parts] == [
        ("p1.1", "t0", "v1"), ("p3.1", "t2", "v2"), ("p3.2", "t2", "v2"),
    ]
