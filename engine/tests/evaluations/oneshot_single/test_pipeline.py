"""One-shot keeps the recorded single-call requests and outputs."""

import json
from pathlib import Path

import pytest

from onolys_engine import Engine, FixtureClient, RunOptions, RunRequest, Transcript
from onolys_engine.constants import EVALUATIONS_DIR

GOLDENS = Path(__file__).resolve().parents[2] / "golden/oneshot"
FIXTURES = EVALUATIONS_DIR / "oneshot-single/fixtures"


@pytest.mark.parametrize("name,mode", [("good_practice", "json_object"), ("short_session", "json_schema")])
async def test_recorded_request_and_report_match_baseline(name, mode, monkeypatch):
    monkeypatch.setenv("LLM_RESPONSE_FORMAT", mode)
    monkeypatch.setenv("DEFAULT_PRESET", "claude")
    monkeypatch.delenv("ROUTES_FILE", raising=False)
    baseline = json.loads((GOLDENS / f"{name}.json").read_text())
    client = FixtureClient(GOLDENS / "recorded")
    engine = Engine.load("oneshot-single")
    transcript = Transcript.model_validate_json((FIXTURES / f"{name}.json").read_text())
    result = await engine.run(
        RunRequest(transcript=transcript, change_goal="Walk more regularly", language="en", preset="claude"),
        RunOptions(llm=client),
    )
    assert result.output == baseline["output"]
    assert len(client.received) == 1
    request = client.received[0]
    assert [[m.role, m.content, m.cache] for m in request.messages] == baseline["messages"]
    assert request.response_schema == baseline["schema"]
    assert request.max_tokens == baseline["max_tokens"]
    info = result.run_info.model_dump()
    assert info["engine"] == "oneshot-single"
    assert "config" not in info
    assert info["usage"]["calls"] == 1
    assert set(result.output) == {"counts", "globals", "tips"}


@pytest.mark.parametrize("span,words,duration", [
    (None, 6001, None),
    (None, 2, 1_500_001),
    ({"start_turn": 0, "end_turn": 1}, 6001, None),
    ({"start_turn": 0, "end_turn": 2}, 2, 1_500_001),
    ({"start_ms": 0, "end_ms": 1_500_001}, 2, 1_500_001),
])
async def test_oversized_portion_fails_before_model_call(span, words, duration):
    from onolys_engine import SessionTooLong

    transcript = Transcript.model_validate({"turns": [
        {"id": "a", "speaker": "A", "text": "word " * words, "start_ms": 0, "end_ms": 1},
        {"id": "b", "speaker": "B", "text": "word", "start_ms": 1, "end_ms": duration or 2},
    ]})
    before = transcript.model_dump()
    client = FixtureClient()
    with pytest.raises(SessionTooLong, match="narrower coded_span"):
        await Engine.load("oneshot-single").run(
            RunRequest(transcript=transcript, coded_span=span, change_goal="walk"),
            RunOptions(llm=client),
        )
    assert client.received == []
    assert transcript.model_dump() == before


@pytest.mark.parametrize("span,timed,duration,words", [
    (None, True, 1_500_000, 5999),
    ({"start_turn": 1, "end_turn": 2}, True, 3_600_000, 6001),
    ({"start_ms": 3_599_999, "end_ms": 3_600_000}, True, 3_600_000, 6001),
    ({"start_turn": 1, "end_turn": 2}, False, 3_600_000, 6001),
])
async def test_boundary_and_narrow_portions_pass(span, timed, duration, words):
    turns = [
        {"id": "a", "speaker": "A", "text": "word " * words},
        {"id": "b", "speaker": "B", "text": "selected"},
    ]
    if timed:
        turns[0].update(start_ms=0, end_ms=duration - 1)
        turns[1].update(start_ms=duration - 1, end_ms=duration)
    transcript = Transcript.model_validate({"duration_ms": duration, "turns": turns})
    before = transcript.model_dump()
    output = json.loads((GOLDENS / "short_session.json").read_text())["output"]
    client = FixtureClient(replies=lambda request: output)
    await Engine.load("oneshot-single").run(
        RunRequest(transcript=transcript, coded_span=span, change_goal="walk"),
        RunOptions(llm=client),
    )
    assert len(client.received) == 1
    assert transcript.model_dump() == before


async def test_schema_feedback_retry_preserves_usage_and_output_shape():
    output = json.loads((GOLDENS / "short_session.json").read_text())["output"]
    replies = [{"counts": {}}, output]
    client = FixtureClient(replies=lambda request: replies.pop(0))
    result = await Engine.load("oneshot-single").run(
        RunRequest(transcript=Transcript(turns=[]), change_goal="walk"), RunOptions(llm=client),
    )
    assert result.output == output
    assert result.run_info.usage.calls == 2
    assert result.run_info.model_dump()["validation"] == {"attempts": 2}
    assert "Validation feedback:" not in client.received[0].messages[-1].content
    assert "Validation feedback:" in client.received[1].messages[-1].content


async def test_whole_untimed_session_checks_header_duration():
    from onolys_engine import SessionTooLong

    engine = Engine.load("oneshot-single")
    transcript = Transcript(turns=[{"id": "t", "speaker": "A", "text": "hello"}], duration_ms=1_500_001)
    with pytest.raises(SessionTooLong):
        engine.check_input(transcript, None)
    with pytest.raises(SessionTooLong):
        await engine.run(RunRequest(transcript=transcript, change_goal="walk"))


async def test_missing_change_goal_fails_before_model_call():
    from onolys_engine import InputError

    client = FixtureClient()
    with pytest.raises(InputError, match="change_goal"):
        await Engine.load("oneshot-single").run(
            RunRequest(transcript=Transcript(turns=[])), RunOptions(llm=client),
        )
    assert client.received == []


async def test_two_invalid_replies_exhaust_retry_and_keep_usage():
    from onolys_engine import OutputInvalid

    client = FixtureClient(replies=lambda request: {"counts": {}})
    with pytest.raises(OutputInvalid) as error:
        await Engine.load("oneshot-single").run(
            RunRequest(transcript=Transcript(turns=[]), change_goal="walk"),
            RunOptions(llm=client),
        )
    assert error.value.attempts == 2
    assert error.value.usage.calls == 2
    assert len(client.received) == 2
