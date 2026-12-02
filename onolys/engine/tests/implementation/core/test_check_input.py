"""Check the selected portion through the preflight and run entry points."""

import pytest
from helpers.builders import session, turn

from onolys_engine import Engine, FixtureClient, RunOptions, RunRequest
from onolys_engine.implementation.core.transcript_v1 import Transcript
from onolys_engine.implementation.scoring.result import CodedSpan
from onolys_engine.implementation.utils.errors import InputError, InvalidCodedSpan, SessionTooLong

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module", params=["miti", "miti-parts", "miti-jev", "oneshot-single", "oneshot-split"])
def engine(request):
    return Engine.load(request.param)


def test_a_normal_session_passes_preflight_without_a_goal_or_roles(engine):
    engine.check_input(session(900), None)
    assert engine.check_input(session(900), CodedSpan(start_turn=2, end_turn=8)) == (
        session(900).turns[2:8]
    )


def test_duration_boundary(engine):
    limit = 25
    engine.check_input(session(limit * 60), None)
    with pytest.raises(SessionTooLong, match=rf"duration_max: session longer than {limit} min") as err:
        engine.check_input(session(limit * 60 + 1), None)
    assert err.value.code == "session_too_long"


def test_a_narrower_span_makes_a_long_session_acceptable(engine):
    engine.check_input(session(3000), CodedSpan(start_ms=0, end_ms=600_000))


def test_word_limit_only_counts_the_selected_turns(engine):
    words = " ".join(["word"] * 6000)
    transcript = Transcript(turns=[turn("t0", "A", words), turn("t1", "B", "extra")])
    with pytest.raises(SessionTooLong, match="coded portion exceeds 6000 words") as err:
        engine.check_input(transcript, None)
    assert err.value.code == "session_too_long"
    engine.check_input(transcript, CodedSpan(start_turn=0, end_turn=1))


async def test_error_precedence_for_an_overlong_and_overword_portion(engine):
    transcript = session(1800)
    transcript.turns[0].text = " ".join(["word"] * 6001)
    expected = "coded portion exceeds 6000 words"

    with pytest.raises(SessionTooLong, match=expected):
        engine.check_input(transcript, None)

    client = FixtureClient()
    with pytest.raises(SessionTooLong, match=expected):
        await engine.run(
            RunRequest(transcript=transcript, speaker_map={"subject": "A"}),
            RunOptions(llm=client),
        )
    assert client.received == []


@pytest.mark.parametrize("goal", [None, ""])
async def test_a_run_requires_a_goal_before_checking_turn_counts(engine, goal):
    client = FixtureClient()
    with pytest.raises(InputError, match="change_goal: parameter 'change_goal' is required"):
        await engine.run(
            RunRequest(transcript=session(120), speaker_map={"subject": "A"}, change_goal=goal),
            RunOptions(llm=client),
        )
    assert client.received == []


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


def test_every_evaluation_declares_the_change_goal_requirement():
    from onolys_engine import Engine

    assert all(Engine.load(name).requires_change_goal for name in Engine.evaluations())
