"""Measuring a selected portion and the portion limits."""

import pytest

from onolys_engine import CodedSpan, InvalidCodedSpan, SessionTooLong, check_coded_span
from onolys_engine.implementation.core.transcript_v1 import Transcript


def transcript():
    return Transcript.model_validate(
        {
            "language": "en",
            "duration_ms": 4000,
            "turns": [
                {"id": "a", "speaker": "T", "text": "first", "start_ms": 0, "end_ms": 1000},
                {"id": "b", "speaker": "C", "text": "second", "start_ms": 1000, "end_ms": 2000},
                {"id": "c", "speaker": "T", "text": "third", "start_ms": 2000, "end_ms": 3000},
            ],
        }
    )


@pytest.mark.parametrize("span,expected", [
    (None, 3000),
    ({"start_turn": 1, "end_turn": 3}, 2000),
    ({"start_ms": 1100, "end_ms": 2100}, 1000),
])
def test_selected_duration_uses_span_semantics(span, expected):
    from onolys_engine.implementation.core.spans import selected_duration_ms

    tx = transcript()
    original = tx.model_dump()
    kept = {None: tx.turns, (1, 3): tx.turns[1:], (1100, 2100): tx.turns[1:3]}
    key = None if span is None else tuple(span.values())
    assert selected_duration_ms(tx, kept[key], span) == expected
    assert tx.model_dump() == original


def test_untimed_selected_duration_never_inherits_whole_header():
    from onolys_engine.implementation.core.spans import selected_duration_ms

    tx = transcript()
    for turn in tx.turns:
        turn.start_ms = turn.end_ms = None
    assert selected_duration_ms(tx, tx.turns, None) == 4000
    assert selected_duration_ms(tx, tx.turns[1:], {"start_turn": 1, "end_turn": 3}) is None


def test_partial_timing_duration_uses_maximum_end_and_minimum_start():
    from onolys_engine.implementation.core.spans import selected_duration_ms

    tx = transcript()
    tx.turns[0].end_ms = None
    tx.turns[1].start_ms = None
    span = {"start_turn": 0, "end_turn": 3}
    assert selected_duration_ms(tx, list(reversed(tx.turns)), span) == 3000


_LIMIT_MS = 25 * 60_000


@pytest.mark.parametrize("span,audio_ms", [
    (None, None),
    (None, _LIMIT_MS),
    (CodedSpan(start_ms=0, end_ms=_LIMIT_MS), None),
    (CodedSpan(start_ms=0, end_ms=_LIMIT_MS), 40 * 60_000),
    (CodedSpan(start_ms=0, end_ms=10_000), 5_000),  # overhanging the end passes
    (CodedSpan(start_turn=0, end_turn=99), 5_000),  # turn spans need the transcript
])
def test_check_coded_span_passes(span, audio_ms):
    check_coded_span(span, audio_ms)


@pytest.mark.parametrize("span,audio_ms", [
    (None, _LIMIT_MS + 1),
    (CodedSpan(start_ms=0, end_ms=_LIMIT_MS + 1), None),
    (CodedSpan(start_ms=60_000, end_ms=60_000 + _LIMIT_MS + 1), 40 * 60_000),
])
def test_check_coded_span_rejects_too_long(span, audio_ms):
    with pytest.raises(SessionTooLong):
        check_coded_span(span, audio_ms)


@pytest.mark.parametrize("start_ms", [5_000, 6_000])
def test_check_coded_span_rejects_a_span_starting_at_or_after_the_end(start_ms):
    with pytest.raises(InvalidCodedSpan):
        check_coded_span(CodedSpan(start_ms=start_ms, end_ms=start_ms + 1000), 5_000)
