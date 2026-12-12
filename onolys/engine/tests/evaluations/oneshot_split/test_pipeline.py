"""Whole-span parallel coding and globals share scoring and representative-run tips."""

import json
from pathlib import Path

import pytest
import yaml
from helpers.equivalence import masked
from helpers.litellm_capture import client as mock_client
from helpers.litellm_capture import mock_reply, route

from onolys_engine import Engine, FixtureClient, RunOptions, RunRequest, SessionTooLong, Transcript
from onolys_engine.implementation.llm import LLMBadOutput, MetricsCollector
from onolys_engine.implementation.utils.constants import DETECT_CLINICIAN_STEP, EVALUATIONS_DIR
from onolys_engine.implementation.utils.errors import AllRunsFailed
from onolys_engine.implementation.utils.validate import validate_output

GOLDENS = Path(__file__).resolve().parents[2] / "golden/oneshot_split"
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures/miti"


def transcript(n=30):
    return Transcript.model_validate({"turns": [
        turn for i in range(n) for turn in (
            {"id": f"a{i}", "speaker": "A", "text": f"Would walking help on day {i}?"},
            {"id": f"b{i}", "speaker": "B", "text": "I could walk after work."},
        )
    ]})


def request(transcript_, n_runs=1):
    return RunRequest(transcript=transcript_, change_goal="walk",
                      speaker_map={"subject": "A", "other": "B"}, n_runs=n_runs)


def reply(req):
    if req.response_model.__name__ == "GlobalsResponse":
        return {"globals": {i: {"score": 3, "reason": "Limited evidence.", "evidence": [],
                                "poor_practice_cited": []}
                            for i in ("cct", "sst", "partnership", "empathy")}}
    if req.response_model.__name__ == "TipsResponse":
        report = json.loads((EVALUATIONS_DIR / "miti/fixtures/evaluation/report_no_rating.json").read_text())
        return {"tips": [{**t, "quote": {"turn_id": t["quote"]["turn_id"],
                                         "text": t["quote"]["text"]}} for t in report["tips"]]}
    turns = json.loads(req.messages[-1].content)["turns"]
    first = {}
    for t in turns:
        if "volley_id" in t:
            first.setdefault(t["volley_id"], t)
    return {"volleys": [{"volley_id": v, "utterances": [
        {"quote": t["text"], "code": "question", "rationale": "Question."}]
    } for v, t in first.items()]}


async def test_recorded_parallel_reading_then_one_tips_call_and_report():
    baseline = json.loads((GOLDENS / "good_practice.json").read_text())
    client = FixtureClient(GOLDENS / "recorded")
    engine = Engine.load("oneshot-split")
    result = await engine.run(
        RunRequest(transcript=Transcript.model_validate_json((FIXTURES / "good_practice.json").read_text()),
                   speaker_map={"subject": "A", "other": "B"},
                   change_goal="walk more during the working week", code_version="fixture-build"),
        RunOptions(llm=client, request_id="req-oneshot-split"),
    )
    assert masked(result.output) == masked(baseline["report"])
    assert validate_output(result.output, engine.output_schema()) == []
    assert len(client.received) == result.run_info.usage.calls == 3
    assert [r.response_model.__name__ for r in client.received] == [
        "CodeResponse", "GlobalsResponse", "TipsResponse"]
    assert client.events[:2] == [("start", 0), ("start", 1)]
    assert client.events.index(("start", 2)) > max(client.events.index(("end", i)) for i in (0, 1))
    for req, expected in zip(client.received, baseline["requests"], strict=True):
        assert [[m.role, m.content, m.cache] for m in req.messages] == expected["messages"]
        assert req.response_model.model_json_schema() == expected["schema"]
    assert result.run_info.engine == "oneshot-split"
    assert result.artifacts["code"]["results"][0]["instances"]
    assert result.output["tips"]
    single = json.loads((GOLDENS.parent / "oneshot_single/good_practice.json").read_text())
    for key in ("behaviours", "globals", "summaries", "tips"):
        assert result.output[key] == single["report"][key]


async def test_all_volleys_in_one_call_without_batch_boundary():
    client = FixtureClient(replies=reply)
    result = await Engine.load("oneshot-split").run(request(transcript()), RunOptions(llm=client))
    codes = [r for r in client.received if r.response_model.__name__ == "CodeResponse"]
    assert len(codes) == 1
    payload = json.loads(codes[0].messages[-1].content)
    assert payload["context"] == []
    assert [t["volley_id"] for t in payload["turns"] if "volley_id" in t] == [
        f"v{i}" for i in range(1, 31)]
    assert codes[0].retry_bad_output is False
    assert result.artifacts["code"]["results"][0]["counts"]["question"] == 30


@pytest.mark.parametrize("failure", ["truncated", "invalid", "missing_volley", "bad_quote"])
async def test_code_failure_has_no_schema_retry_drop_retry_halving_or_tips(failure):
    def bad(req):
        if req.response_model.__name__ != "CodeResponse":
            return reply(req)
        if failure in {"truncated", "invalid"}:
            return LLMBadOutput(failure)
        out = reply(req)
        if failure == "missing_volley":
            out["volleys"].pop()
        else:
            for volley in out["volleys"]:
                volley["utterances"][0]["quote"] = "Invented quote."
        return out

    client = FixtureClient(replies=bad)
    with pytest.raises(AllRunsFailed):
        await Engine.load("oneshot-split").run(request(transcript()), RunOptions(llm=client))
    assert [r.response_model.__name__ for r in client.received] == ["CodeResponse", "GlobalsResponse"]
    assert client.received[0].retry_bad_output is False


@pytest.mark.parametrize("mock", [mock_reply('{"counts": {}}'),
                                  mock_reply('{"volleys": []}', finish_reason="length")])
async def test_provider_code_validation_is_not_retried(mock):
    # Globals retains its shared retries; only the CodeResponse record must be single-attempt.
    metrics = MetricsCollector()
    llm = mock_client({"mid": route(mock, max_retries=2)})
    with pytest.raises(AllRunsFailed):
        await Engine.load("oneshot-split").run(request(transcript(5)), RunOptions(llm=llm, metrics=metrics))
    code = [r for r in metrics.records if r["unit"].startswith("v1-")]
    assert len(code) == 1
    assert code[0]["attempts"] == 1
    assert code[0]["ok"] is False


@pytest.mark.parametrize("words,duration", [(2, 1_500_001)])
async def test_oversized_portion_fails_before_calls(words, duration):
    client = FixtureClient()
    tr = Transcript.model_validate({"turns": [
        {"id": "a", "speaker": "A", "text": "word " * words, "start_ms": 0, "end_ms": duration}
    ]})
    with pytest.raises(SessionTooLong):
        await Engine.load("oneshot-split").run(request(tr), RunOptions(llm=client))
    assert client.received == []


def test_builtins_share_report_schema_and_name_models_only_for_detection():
    assert {"miti", "oneshot-single", "oneshot-split"} <= set(Engine.evaluations())
    schema = Engine.load("miti").output_schema()
    for name in ("miti", "oneshot-single", "oneshot-split"):
        engine = Engine.load(name)
        assert engine.output_schema() == schema
        raw = yaml.safe_load((EVALUATIONS_DIR / name / "pipeline.yaml").read_text())

        def walk(entries):
            for entry in entries:
                yield entry
                yield from walk(entry.get("parallel", []))
                yield from walk(entry.get("steps", []))

        fixed_models = [
            (entry.get("use"), entry["with"]["model"])
            for entry in walk(raw["steps"])
            if "model" in entry.get("with", {})
        ]
        if name == "miti":
            assert fixed_models == [(DETECT_CLINICIAN_STEP, engine.clinician_detection_model)]
        else:
            assert fixed_models == []


@pytest.mark.parametrize("evaluation", ["oneshot-single", "oneshot-split"])
async def test_repeats_aggregate_and_tips_use_middle_representative_reading(evaluation):
    code_calls = 0

    def tips_for(title):
        return [{"title": title, "item_id": item, "observation": "Try exploring the next step.",
                 "quote": {"turn_id": "a0", "text": "Would walking help on day 0?"},
                 "alternative": "What might make a walk possible?",
                 "why_it_matters": "This invites a concrete plan."}
                for item in ("sr", "question", "gi")]

    def varied(req):
        nonlocal code_calls
        kind = req.response_model.__name__
        if kind == "TipsResponse":
            return {"tips": tips_for("Representative reading")}
        out = reply(req)
        if kind == "GlobalsResponse":
            return out
        index = code_calls
        code_calls += 1
        for i, volley in enumerate(out["volleys"]):
            volley["utterances"] = ([{**volley["utterances"][0], "code": "sr"}]
                                    if i < [0, 1, 3][index] else [])
        if kind == "OneshotResponse":
            out.update(reply_globals(), tips=tips_for(f"Reading {index}"))
        return out

    def reply_globals():
        return {"globals": {i: {"score": 3, "reason": "Limited evidence.", "evidence": [],
                                "poor_practice_cited": []}
                            for i in ("cct", "sst", "partnership", "empathy")}}

    client = FixtureClient(replies=varied)
    engine = Engine.load(evaluation)
    result = await engine.run(request(transcript(5), n_runs=3), RunOptions(llm=client))
    artifact = result.artifacts["code"]
    assert [r["run_index"] for r in artifact["results"]] == [0, 1, 2]
    assert artifact["aggregate"]["representative_run"] == 1
    stat = artifact["aggregate"]["counts"]["sr"]
    assert stat == {"mean": pytest.approx(4 / 3), "min": 0, "max": 3, "values": [0, 1, 3]}
    assert result.output["header"]["n_runs"] == 3
    assert validate_output(result.output, engine.output_schema()) == []
    assert len(result.output["tips"]) == 3
    assert code_calls == 3
    tip_requests = [r for r in client.received if r.response_model.__name__ == "TipsResponse"]
    if evaluation == "oneshot-single":
        assert len(client.received) == 3
        assert tip_requests == []
        assert {t["title"] for t in result.output["tips"]} == {"Reading 1"}
    else:
        assert len(client.received) == 7
        assert len(tip_requests) == 1
        tips_index = client.received.index(tip_requests[0])
        assert client.events.index(("start", tips_index)) > max(
            client.events.index(("end", i)) for i in range(tips_index))
        view = json.loads(tip_requests[0].messages[-1].content)["onolys"]
        assert view["counts"]["sr"] == 1
        assert [i["turn_id"] for i in view["instances"]] == ["a0"]


async def test_narrow_selected_portion_uses_shared_limits_and_both_readings():
    selected = [
        {"id": f"s{i}", "speaker": "A" if i < 5 else "B", "text": "Would walking help?",
         "start_ms": 3_599_992 + i, "end_ms": 3_599_993 + i}
        for i in range(8)
    ]
    tr = Transcript.model_validate({"duration_ms": 3_600_000, "turns": [
        {"id": "excluded", "speaker": "A", "text": "word " * 6001,
         "start_ms": 0, "end_ms": 3_599_992},
        *selected,
    ]})
    client = FixtureClient(replies=reply)
    await Engine.load("oneshot-split").run(
        RunRequest.model_validate({**request(tr).model_dump(),
                                   "coded_span": {"start_turn": 1, "end_turn": 9}}),
        RunOptions(llm=client),
    )
    for req in client.received[:2]:
        payload = json.loads(req.messages[-1].content)
        assert {t["text"] for t in payload["turns"]} == {"Would walking help?"}


async def test_shared_globals_and_insufficient_tips_retries_are_preserved():
    globals_calls = 0

    def retry(req):
        nonlocal globals_calls
        if req.response_model.__name__ == "GlobalsResponse":
            globals_calls += 1
            if globals_calls == 1:
                return LLMBadOutput("invalid globals")
        if req.response_model.__name__ == "TipsResponse":
            return {"tips": []}
        return reply(req)

    client = FixtureClient(replies=retry)
    result = await Engine.load("oneshot-split").run(request(transcript(5)), RunOptions(llm=client))
    kinds = [r.response_model.__name__ for r in client.received]
    assert kinds.count("CodeResponse") == 1
    assert kinds.count("GlobalsResponse") == 2
    assert kinds.count("TipsResponse") == 2
    assert result.output["tips"] == []
    assert "fewer_tips" in {w["code"] for w in result.output["warnings"]}


async def test_report_hashes_shared_framing_after_parallel_repeated_runs():
    from onolys_engine.implementation.scoring.provenance import hash_files

    result = await Engine.load("oneshot-split").run(
        request(transcript(5), n_runs=3), RunOptions(llm=FixtureClient(replies=reply)),
    )
    folder = EVALUATIONS_DIR / "oneshot-split"
    sources = [f"../../shared/prompts/{name}.md" for name in ("code", "globals", "tips")]
    info = result.output["run_info"]
    assert info["miti"]["prompt_hashes"] == {
        name: hash_files([folder / name]) for name in sources
    }
    assert info["evaluation"]["prompt_hashes"] == {
        name: hash_files([folder / name]) for name in (sources[-1], "../../shared/report.yaml")
    }
    assert result.artifacts["code"]["run_info"]["prompt_hashes"] == info["miti"]["prompt_hashes"]
