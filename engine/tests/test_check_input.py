"""`Engine.check_input` rejects what the api used to check before a run is reserved."""

import pytest
from helpers.builders import session, turn

from onolys_engine import Engine
from onolys_engine.errors import InvalidCodedSpan, SessionTooLong
from onolys_engine.scoring.result import CodedSpan
from onolys_engine.transcript_v1 import Transcript

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def engine():
    return Engine.load("miti")


def test_a_normal_session_passes(engine):
    engine.check_input(session(900), None)
    engine.check_input(session(900), CodedSpan(start_turn=2, end_turn=8))
    engine.check_input(session(1500), None)  # 25 minutes is allowed


def test_over_25_minutes_is_session_too_long(engine):
    with pytest.raises(SessionTooLong, match="narrower coded_span") as err:
        engine.check_input(session(1501), None)
    assert err.value.code == "session_too_long"


def test_a_narrower_span_makes_a_long_session_acceptable(engine):
    engine.check_input(session(3000), CodedSpan(start_ms=0, end_ms=600_000))


def test_more_than_6000_words_is_session_too_long(engine):
    words = " ".join(["word"] * 601)
    t = Transcript(turns=[turn(f"t{i}", "AB"[i % 2], words) for i in range(10)])
    with pytest.raises(SessionTooLong) as err:
        engine.check_input(t, None)
    assert err.value.code == "session_too_long"
    engine.check_input(t, CodedSpan(start_turn=0, end_turn=9))  # 5409 words


@pytest.mark.parametrize(
    "span",
    [CodedSpan(start_turn=0, end_turn=999), CodedSpan(start_ms=900_000_000, end_ms=900_060_000)],
)
def test_a_span_that_does_not_fit_the_transcript_is_invalid(engine, span):
    with pytest.raises(InvalidCodedSpan) as err:
        engine.check_input(session(600), span)
    assert err.value.code == "invalid_coded_span"


def test_a_time_span_on_an_untimed_transcript_is_invalid(engine):
    t = Transcript(turns=[turn(f"t{i}", "AB"[i % 2]) for i in range(6)])
    with pytest.raises(InvalidCodedSpan, match="timestamps"):
        engine.check_input(t, CodedSpan(start_ms=0, end_ms=60_000))
