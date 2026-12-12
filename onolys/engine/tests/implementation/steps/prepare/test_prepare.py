"""Role marking, span selection and language."""

import pytest
from helpers.builders import role_turns, session, turn
from helpers.demo import make_state

from onolys_engine.implementation.core.transcript_v1 import Transcript
from onolys_engine.implementation.steps.prepare.prepare import (
    language_of,
    mark_roles,
    mark_roles_step,
    select_span,
)
from onolys_engine.implementation.utils.errors import InputError, InvalidCodedSpan

pytestmark = pytest.mark.unit

SM = {"subject": "A", "other": "B"}


def test_mark_roles_requires_subject():
    with pytest.raises(InputError):
        mark_roles(session(120), {})


def test_every_other_speaker_is_other_without_an_other_entry():
    t = Transcript(turns=[turn("t0", "A"), turn("t1", "Z")])
    turns, warnings = mark_roles(t, {"subject": "A"})
    assert [rt.role for rt in turns] == ["subject", "other"] and warnings == []


def test_unknown_speaker_treated_as_other_with_one_warning():
    t = Transcript(turns=[turn("t0", "A"), turn("t1", "Z"), turn("t2", "unknown"), turn("t3", "B")])
    turns, warnings = mark_roles(t, SM)
    assert [rt.role for rt in turns] == ["subject", "other", "other", "other"]
    assert [w.code for w in warnings] == ["unknown_speaker"]
    assert warnings[0].affected_turn_count == 2
    assert "t1" in warnings[0].detail and "t2" in warnings[0].detail


def test_mark_roles_step_stores_turns_and_warnings(tmp_path):
    state = make_state(tmp_path, transcript=session(240), speaker_map=SM)
    state = mark_roles_step(state)
    assert len(state.turns) == len(state.transcript.turns) and state.warnings == []


def test_role_marking_preserves_selected_span_and_warns_about_unknown_speakers(tmp_path):
    transcript = Transcript(turns=[turn("t0", "Z"), turn("t1", "A"), turn("t2", "B")])
    state = make_state(
        tmp_path, transcript=transcript, speaker_map=SM,
        coded_span={"start_turn": 1, "end_turn": 3},
    )
    state.turns = role_turns([("Z", "x"), ("A", "x"), ("B", "x")])
    state = mark_roles_step(select_span(state))
    assert [(rt.turn.id, rt.role) for rt in state.turns] == [("t1", "subject"), ("t2", "other")]
    assert [warning.code for warning in state.warnings] == ["unknown_speaker"]


def timed_turns(bounds):
    turns = role_turns([("A", "x")] * len(bounds))
    for rt, (s, e) in zip(turns, bounds, strict=True):
        object.__setattr__(rt, "turn", rt.turn.model_copy(update={"start_ms": s, "end_ms": e}))
    return turns


def keep(turns, span):
    state = make_state("unused", transcript=Transcript(turns=[rt.turn for rt in turns]),
                       speaker_map=SM, coded_span=span)
    state.turns = turns
    return select_span(state)


def test_partial_overlap_turn_included_whole():
    turns = timed_turns([(0, 9000), (9000, 20000), (29000, 40000), (30000, 40000)])
    state = keep(turns, {"start_ms": 10000, "end_ms": 30000})
    assert [r.turn.id for r in state.turns] == ["t1", "t2"] and state.warnings == []
    assert state.turns[0].turn.end_ms == 20000


def test_missing_end_ms_falls_back_to_start():
    turns = timed_turns([(5000, None), (15000, None)])
    state = keep(turns, {"start_ms": 10000, "end_ms": 30000})
    assert [r.turn.id for r in state.turns] == ["t1"]


def test_untimed_turns_are_kept_with_a_time_range():
    turns = timed_turns([(0, 9000), (None, None), (15000, 16000)])
    state = keep(turns, {"start_ms": 10000, "end_ms": 30000})
    assert [r.turn.id for r in state.turns] == ["t1", "t2"]


def test_time_range_selecting_no_turns_is_invalid():
    state = make_state(
        "unused", transcript=session(600), speaker_map=SM,
        coded_span={"start_ms": 900_000, "end_ms": 960_000},
    )
    state.turns = mark_roles(state.transcript, SM)[0]
    with pytest.raises(InvalidCodedSpan, match="invalid_coded_span"):
        select_span(state)


def test_time_span_rejected_without_timestamps():
    t = Transcript(turns=[turn(f"t{i}", "AB"[i % 2]) for i in range(4)])
    state = make_state("unused", transcript=t, speaker_map=SM,
                       coded_span={"start_ms": 0, "end_ms": 60000})
    state.turns = mark_roles(t, SM)[0]
    with pytest.raises(InvalidCodedSpan, match="invalid_coded_span"):
        select_span(state)


def selected(transcript, **request):
    state = make_state("unused", transcript=transcript, speaker_map=SM, **request)
    state.turns = mark_roles(transcript, SM)[0]
    return select_span(state)


def test_honors_caller_turn_span_and_measures_it():
    state = selected(session(1200), coded_span={"start_turn": 2, "end_turn": 12})
    assert [rt.turn.id for rt in state.turns] == [f"t{i}" for i in range(2, 12)]
    assert state.span.selected_duration_ms == 600000 and state.span.mode == "explicit"


def test_whole_session_duration_comes_from_turns_not_the_header():
    t = session(840).model_copy(update={"duration_ms": 40 * 60_000})  # stale header
    state = selected(t)
    assert state.span.selected_duration_ms == 840_000 and state.span.mode == "whole"


def test_duration_is_the_latest_turn_end_not_first_to_last():
    t = session(660, step_s=120)
    shifted = []
    for x in t.turns:
        end = min(x.end_ms + 90_000, 660_000)
        shifted.append(x.model_copy(update={"start_ms": min(x.start_ms + 90_000, end), "end_ms": end}))
    assert selected(Transcript(turns=shifted)).span.selected_duration_ms == 660_000


def test_turn_span_duration_is_relative_to_the_selected_range():
    state = selected(session(3000), coded_span={"start_turn": 30, "end_turn": 40})
    assert state.span.selected_duration_ms == 600000


@pytest.mark.parametrize(
    ("request_lang", "transcript_lang", "expected"),
    [("de", "en", "de"), (None, "fr", "fr"), ("auto", "fr", "fr"), (None, None, "und")],
)
def test_language_is_the_requests_else_the_transcripts_else_und(request_lang, transcript_lang, expected):
    t = Transcript(language=transcript_lang, turns=[turn("t0")])
    assert language_of(make_state("unused", transcript=t, language=request_lang)) == expected


def test_span_selection_preserves_the_existing_role_turns():
    turns = timed_turns([(0, 1000), (1000, 2000), (2000, 3000)])
    state = keep(turns, {"start_turn": 1, "end_turn": 3})
    assert state.turns == turns[1:]
    assert state.turns[0] is turns[1] and state.turns[1] is turns[2]
