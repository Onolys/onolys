import pytest
from helpers.builders import session, turn

from onolys_engine.models.result import CodedSpan
from onolys_engine.scoring.span import MAX_CODED_S, SpanChoice, default_window, select_coded_span
from onolys_engine.transcript import Transcript

pytestmark = pytest.mark.unit


def test_at_most_20_min_is_whole():
    c = default_window(session(MAX_CODED_S), "s1")
    assert isinstance(c, SpanChoice)
    assert c.coded_span is None and c.mode == "whole" and c.duration_s == MAX_CODED_S
    assert c.seed == "s1" and c.warnings == []


def test_over_20_min_picks_window_inside_session():
    total = 2470
    c = default_window(session(total), "s1")
    assert c.mode == "random_window" and c.duration_s == total
    span = c.coded_span
    assert span.end_ms - span.start_ms == MAX_CODED_S * 1000
    assert 0 <= span.start_ms and span.end_ms <= total * 1000
    assert isinstance(span, CodedSpan)
    assert [(w.code, w.severity) for w in c.warnings] == [("coded_window", "info")]
    assert "of a 41:10 session" in c.warnings[0].detail


def test_same_seed_same_window_across_calls():
    a = default_window(session(3000), "abc").coded_span
    b = default_window(session(3000), "abc").coded_span
    assert a == b


def test_stable_known_value_across_processes():
    # sha256-derived (not salted hash()): pinned so a change is noticed.
    assert default_window(session(3000), "abc").coded_span.start_ms == 63000


def test_different_seeds_vary():
    froms = {default_window(session(3600), f"seed-{i}").coded_span.start_ms for i in range(20)}
    assert len(froms) > 5


def test_no_timestamps_is_whole():
    t = Transcript(turns=[turn("a", "A", "x"), turn("b", "B", "y")])
    c = default_window(t, "s")
    assert c.coded_span is None and c.mode == "whole" and c.duration_s is None
    assert c.warnings == []


def test_duration_falls_back_to_start_ms():
    t = Transcript(turns=[turn("a", "A", "x", start_ms=1_500_000)])
    c = default_window(t, "s")
    assert c.duration_s == 1500 and c.mode == "random_window"
    assert c.coded_span.start_ms <= 300000


def test_whole_default_does_not_choose_window():
    c = select_coded_span(session(1440), "s")
    assert c.mode == "whole" and c.coded_span is None and c.warnings == []


def test_explicit_span_is_kept_and_info_carries_its_bounds():
    c = select_coded_span(session(600), "s", {"start_turn": 2, "end_turn": 5})
    assert c.mode == "explicit" and c.coded_span.start_turn == 2
    assert c.info().model_dump()["end_turn"] == 5


@pytest.mark.parametrize("span", [
    {}, {"start_turn": 0}, {"start_turn": -1, "end_turn": 2},
    {"start_turn": 2, "end_turn": 2}, {"start_turn": 0, "end_turn": 11},
    {"start_turn": 0.0, "end_turn": 2}, {"start_turn": False, "end_turn": 2},
    {"start_ms": 0, "end_ms": 60000, "start_turn": 0, "end_turn": 2},
    {"start_ms": 10, "end_ms": 0}, {"from_s": 0, "to_s": 60},
])
def test_invalid_explicit_spans_fail(span):
    from onolys_engine.errors import InvalidCodedSpan

    with pytest.raises(InvalidCodedSpan, match="invalid_coded_span") as error:
        select_coded_span(session(600), "s", span)
    assert error.value.code == "invalid_coded_span"
