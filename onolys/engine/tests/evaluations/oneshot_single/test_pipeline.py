"""Single-call proposals use shared evidence verification, scoring and reporting."""

import json
import time
from pathlib import Path

import pytest
from helpers.builders import session
from helpers.equivalence import masked
from helpers.litellm_capture import client as mock_client
from helpers.litellm_capture import mock_reply, route

from onolys_engine import Engine, FixtureClient, RunOptions, RunRequest, Transcript
from onolys_engine.implementation.llm import LLMBadOutput, MetricsCollector
from onolys_engine.implementation.utils.errors import AllRunsFailed
from onolys_engine.implementation.utils.validate import validate_output

GOLDENS = Path(__file__).resolve().parents[2] / "golden/oneshot_single"
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures/miti"


def empty_reply(request):
    return {
        "volleys": [{"volley_id": v, "utterances": []} for v in dict.fromkeys(
            t["volley_id"] for t in json.loads(request.messages[-1].content)["turns"]
            if "volley_id" in t
        )],
        "globals": {i: {"score": 3, "reason": "Limited evidence.", "evidence": [],
                        "poor_practice_cited": []}
                    for i in ("cct", "sst", "partnership", "empathy")},
        "tips": [],
    }


async def test_recorded_request_and_report_match_baseline():
    baseline = json.loads((GOLDENS / "good_practice.json").read_text())
    client = FixtureClient(GOLDENS / "recorded")
    engine = Engine.load("oneshot-single")
    transcript = Transcript.model_validate_json((FIXTURES / "good_practice.json").read_text())
    result = await engine.run(
        RunRequest(transcript=transcript, speaker_map={"subject": "A", "other": "B"},
                   change_goal="walk more during the working week", code_version="fixture-build"),
        RunOptions(llm=client, request_id="req-oneshot"),
    )
    assert masked(result.output) == masked(baseline["report"])
    assert validate_output(result.output, engine.output_schema()) == []
    assert len(client.received) == result.run_info.usage.calls == 1
    request = client.received[0]
    assert [[m.role, m.content, m.cache] for m in request.messages] == baseline["messages"]
    assert request.response_model.model_json_schema() == baseline["schema"]
    assert request.max_tokens == 64000 and request.retry_bad_output is False
    assert list(request.response_model.model_fields) == ["volleys", "globals", "tips"]
    assert result.run_info.engine == "oneshot-single"
    assert result.output["behaviours"]
    assert result.output["tips"]
    assert result.artifacts["code"]["results"][0]["instances"]

    texts = {t.id: t.text for t in transcript.turns}
    run = result.artifacts["code"]["results"][0]
    for instance in run["instances"]:
        assert texts[instance["turn_id"]][instance["start"]:instance["end"]] == instance["quote"]
    for rating in run["globals"].values():
        for evidence in rating["evidence"]:
            assert texts[evidence["turn_id"]][evidence["start"]:evidence["end"]] == evidence["quote"]
    for tip in result.output["tips"]:
        quote = tip["quote"]
        assert texts[quote["turn_id"]][quote["start"]:quote["end"]] == quote["text"]


@pytest.mark.parametrize("mock", [mock_reply('{"counts": {}}'),
                                  mock_reply('{"volleys": []}', finish_reason="length")])
async def test_invalid_provider_reply_fails_once_with_usage_and_deadline(mock):
    metrics = MetricsCollector()
    llm = mock_client({"mid": route(mock, max_retries=2)})
    deadline = time.monotonic() + 30
    with pytest.raises(AllRunsFailed):
        await Engine.load("oneshot-single").run(
            RunRequest(transcript=session(900), change_goal="walk", model="mid",
                       speaker_map={"subject": "A"}),
            RunOptions(llm=llm, metrics=metrics, deadline=deadline),
        )
    assert len(metrics.records) == 1
    assert metrics.records[0]["attempts"] == 1
    assert metrics.records[0]["input_tokens"] == 10
    assert metrics.records[0]["output_tokens"] == 4
    assert metrics.records[0]["ok"] is False


@pytest.mark.parametrize("failure", ["truncated", "invalid", "missing_volley", "bad_quote"])
async def test_bad_reply_fails_without_retry_or_halving(failure):
    def reply(request):
        if failure in {"truncated", "invalid"}:
            return LLMBadOutput(failure)
        result = empty_reply(request)
        if failure == "missing_volley":
            result["volleys"] = []
        else:
            result["volleys"][0]["utterances"] = [
                {"quote": "made up quote", "code": "sr", "rationale": "invented"}]
        return result
    client = FixtureClient(replies=reply)
    transcript = session(900)
    with pytest.raises(AllRunsFailed):
        await Engine.load("oneshot-single").run(
            RunRequest(transcript=transcript, change_goal="walk", speaker_map={"subject": "A"}),
            RunOptions(llm=client),
        )
    assert len(client.received) == 1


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
            RunRequest(transcript=transcript, coded_span=span, change_goal="walk", speaker_map={"subject": "A", "other": "B"}),
            RunOptions(llm=client),
        )
    assert client.received == []
    assert transcript.model_dump() == before


@pytest.mark.parametrize("span,timed,duration,words", [
    (None, True, 1_500_000, 5992),
    ({"start_turn": 1, "end_turn": 9}, True, 3_600_000, 6001),
    ({"start_ms": 3_599_992, "end_ms": 3_600_000}, True, 3_600_000, 6001),
    ({"start_turn": 1, "end_turn": 9}, False, 3_600_000, 6001),
])
async def test_boundary_and_narrow_portions_pass(span, timed, duration, words):
    # One long turn, then the 5 clinician and 3 client turns the selected portion needs.
    turns = [{"id": "a", "speaker": "A", "text": "word " * words}] + [
        {"id": f"s{i}", "speaker": "A" if i < 5 else "B", "text": "selected"} for i in range(8)
    ]
    if timed:
        turns[0].update(start_ms=0, end_ms=duration - 8)
        for i, t in enumerate(turns[1:]):
            t.update(start_ms=duration - 8 + i, end_ms=duration - 7 + i)
    transcript = Transcript.model_validate({"duration_ms": duration, "turns": turns})
    before = transcript.model_dump()
    client = FixtureClient(replies=empty_reply)
    await Engine.load("oneshot-single").run(
        RunRequest(transcript=transcript, coded_span=span, change_goal="walk", speaker_map={"subject": "A", "other": "B"}),
        RunOptions(llm=client),
    )
    assert len(client.received) == 1
    assert transcript.model_dump() == before



async def test_whole_untimed_session_checks_header_duration():
    from onolys_engine import SessionTooLong

    engine = Engine.load("oneshot-single")
    transcript = Transcript(turns=[{"id": "t", "speaker": "A", "text": "hello"}], duration_ms=1_500_001)
    with pytest.raises(SessionTooLong):
        engine.check_input(transcript, None)
    with pytest.raises(SessionTooLong):
        await engine.run(RunRequest(transcript=transcript, change_goal="walk", speaker_map={"subject": "A"}))


async def test_missing_change_goal_fails_before_model_call():
    from onolys_engine import InputError

    client = FixtureClient()
    with pytest.raises(InputError, match="change_goal"):
        await Engine.load("oneshot-single").run(
            RunRequest(transcript=Transcript(turns=[]), speaker_map={"subject": "A"}), RunOptions(llm=client),
        )
    assert client.received == []
