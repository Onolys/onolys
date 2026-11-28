"""One-shot execution uses one call and preserves the selected schema and route."""

import asyncio
import json

import pytest
import yaml
from onolys_engine.context import RunContext
from onolys_engine.errors import ConfigError, InputError
from onolys_engine.llm import FixtureClient
from onolys_engine.llm.errors import LLMBadOutput
from onolys_engine.llm.routes import Route
from onolys_engine.llm.types import MetricsCollector
from onolys_engine.transcript_v1 import TranscriptV1

from onolys_oneshot import OneshotEngine
from onolys_oneshot.config import load_config


@pytest.fixture
def configs(tmp_path, monkeypatch):
    for name in ("miti", "other"):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "config.yaml").write_text(yaml.safe_dump({
            "name": name, "version": "test-2", "max_output_tokens": 123,
            "inputs": ["transcript", "params"], "schema_hint": True,
            "params_schema": {"type": "object", "properties": {"change_goal": {"type": "string"}}},
        }))
        (directory / "instructions.md").write_text("Use only the supplied source.")
        (directory / "schema.json").write_text(json.dumps({
            "$id": f"urn:test:{name}", "type": "object",
            "properties": {name: {"type": "string"}}, "required": [name],
            "additionalProperties": False,
        }))
    monkeypatch.setattr("onolys_oneshot.config._root", lambda root: root or tmp_path)
    return tmp_path


@pytest.fixture
def transcript():
    return TranscriptV1.model_validate({"turns": [
        {"id": "a", "speaker": "A", "text": "Before"},
        {"id": "b", "speaker": "B", "text": "Selected"},
    ]})


def fake_llm(*, mode="json_schema", error=None):
    """The one stub client, with the routes a live client would resolve."""
    client = FixtureClient(error=error, replies=lambda req: {"miti": "ok"})
    client.routes = {"mid": Route(litellm_id="provider/actual", structured_output_mode=mode)}
    return client


def system_of(req):
    return "\n\n".join(m.content for m in req.messages if m.role == "system")


def user_of(req):
    return next(m.content for m in req.messages if m.role == "user")


def context(llm, feedback=None):
    return RunContext(llm=llm, metrics=MetricsCollector(), request_id="test",
                      deadline=456.0, feedback=feedback)


async def test_single_call_with_feedback_and_complete_provenance(configs, transcript):
    engine = OneshotEngine()
    llm = fake_llm()
    ctx = context(llm, "Fix required fields.")
    # Existing collector records must never be charged to this run.
    ctx.metrics.records.append({"input_tokens": 999, "cost_usd": 99})
    params = {"config": "miti", "change_goal": "Read", "coded_span": {"start_turn": 1, "end_turn": 2}}
    result = await engine.run(ctx, transcript, params)
    assert len(llm.received) == 1
    request = llm.received[0]
    assert request.temperature == 0
    assert request.response_schema == engine.output_schema()
    assert request.response_model is None
    assert request.model == "mid"
    assert request.max_tokens == 123
    assert request.deadline == 456.0
    assert "Before" not in user_of(request)
    assert user_of(request).index("Selected") < user_of(request).index('"change_goal"') < user_of(request).index(ctx.feedback)
    assert user_of(request).endswith(ctx.feedback)
    assert "Output JSON Schema:" not in system_of(request)
    assert type(result.output) is dict
    assert result.output == {"miti": "ok"}
    info = result.run_info.model_dump()
    assert info["engine"] == "oneshot"
    assert info["config"] == "miti"
    assert info["config_hash"] == load_config("miti").config_hash
    assert info["span"] == params["coded_span"]
    assert info["model"] == "fixture"
    assert info["route"] == "oneshot"
    assert info["structured_output_mode"] == "json_schema"
    assert info["usage"]["calls"] == 1
    assert params["config"] == "miti"


async def test_object_mode_uses_actual_client_route_and_null_unpriced_cost(configs, transcript):
    llm = fake_llm(mode="json_object")
    result = await OneshotEngine().run(context(llm), transcript, {"config": "miti"})
    assert "Output JSON Schema:" in system_of(llm.received[0])
    assert result.run_info.structured_output_mode == "json_object"
    assert result.run_info.usage.cost_usd is None
    assert result.run_info.span == {"start_turn": 0, "end_turn": 2}


async def test_fixture_client_without_routes_resolves_requested_preset(configs, transcript, monkeypatch):
    llm = fake_llm(mode="json_object")
    del llm.routes
    presets = []

    def resolve(name):
        presets.append(name)
        return {"mid": Route(litellm_id="fixture", structured_output_mode="json_object")}, {}

    monkeypatch.setattr("onolys_oneshot.engine.resolve_preset", resolve)
    result = await OneshotEngine().run(context(llm), transcript, {"config": "miti", "preset": "test-preset"})
    assert presets == ["test-preset"]
    assert result.run_info.structured_output_mode == "json_object"


async def test_schema_exception_propagates_without_engine_retry(configs, transcript):
    error = LLMBadOutput("bad schema")
    llm = fake_llm(error=error)
    with pytest.raises(LLMBadOutput) as raised:
        await OneshotEngine().run(context(llm), transcript, {"config": "miti"})
    assert raised.value is error
    assert len(llm.received) == 1


async def test_invalid_dict_is_returned_for_wrapper_validation(configs, transcript):
    # The engine delegates schema validation/retry to run_validated.
    llm = fake_llm()
    result = await OneshotEngine(config="other").run(context(llm), transcript, {"config": "other"})
    assert result.output == {"miti": "ok"}
    assert len(llm.received) == 1


@pytest.mark.parametrize("params", [{}, {"config": "absent"}, {"config": "other"}, {"config": None}])
async def test_missing_unknown_or_unbound_config_rejected_before_call(configs, transcript, params):
    llm = fake_llm()
    with pytest.raises(InputError):
        await OneshotEngine().run(context(llm), transcript, params)
    assert llm.received == []


def test_unknown_constructor_config_is_input_error(configs):
    with pytest.raises(InputError):
        OneshotEngine(config="absent")


async def test_bound_schemas_stable_before_after_and_during_concurrent_runs(configs, transcript):
    engines = [OneshotEngine(), OneshotEngine(config="other")]
    schemas = [engine.output_schema() for engine in engines]
    assert [schema["$id"] for schema in schemas] == ["urn:test:miti", "urn:test:other"]
    schemas[0]["required"].append("mutated")
    assert engines[0].output_schema()["required"] == ["miti"]
    await asyncio.gather(*[
        engine.run(context(fake_llm()), transcript, {"config": name})
        for engine, name in zip(engines, ["miti", "other"], strict=True)
    ])
    assert [engine.output_schema()["required"] for engine in engines] == [["miti"], ["other"]]


async def test_unknown_route_fails_before_call(configs, transcript):
    llm = fake_llm()
    llm.routes = {}
    with pytest.raises(ConfigError):
        await OneshotEngine().run(context(llm), transcript, {"config": "miti"})
    assert llm.received == []


@pytest.mark.parametrize("span,words,duration", [
    (None, 6001, None),
    (None, 2, 1_500_001),
    ({"start_turn": 0, "end_turn": 1}, 6001, None),
    ({"start_turn": 0, "end_turn": 2}, 2, 1_500_001),
    ({"start_ms": 0, "end_ms": 1_500_001}, 2, 1_500_001),
])
async def test_oversized_coded_portion_rejected_before_model_call(configs, span, words, duration):
    from onolys_engine.errors import SessionTooLong

    tx = TranscriptV1.model_validate({"turns": [
        {"id": "a", "speaker": "A", "text": "word " * words,
         "start_ms": 0, "end_ms": 1},
        {"id": "b", "speaker": "B", "text": "word", "start_ms": 1,
         "end_ms": duration or 2},
    ]})
    original = tx.model_dump()
    llm = fake_llm()
    with pytest.raises(SessionTooLong, match="narrower coded_span") as error:
        await OneshotEngine().run(context(llm), tx, {"config": "miti", "coded_span": span})
    assert error.value.code == "session_too_long"
    assert llm.received == []
    assert tx.model_dump() == original


@pytest.mark.parametrize("span,timed,duration,words", [
    (None, True, 1_500_000, 5999),
    ({"start_turn": 1, "end_turn": 2}, True, 3_600_000, 6001),
    ({"start_ms": 3_599_999, "end_ms": 3_600_000}, True, 3_600_000, 6001),
    ({"start_turn": 1, "end_turn": 2}, False, 3_600_000, 6001),
])
async def test_coded_portion_boundaries_and_narrow_long_sources_pass(configs, span, timed, duration, words):
    turns = [
        {"id": "a", "speaker": "A", "text": "word " * words},
        {"id": "b", "speaker": "B", "text": "selected"},
    ]
    if timed:
        turns[0].update(start_ms=0, end_ms=duration - 1)
        turns[1].update(start_ms=duration - 1, end_ms=duration)
    tx = TranscriptV1.model_validate({"duration_ms": duration, "turns": turns})
    original = tx.model_dump()
    llm = fake_llm()
    await OneshotEngine().run(context(llm), tx, {"config": "miti", "coded_span": span})
    assert len(llm.received) == 1
    assert tx.model_dump() == original


async def test_untimed_whole_session_uses_header_duration(configs, transcript):
    from onolys_engine.errors import SessionTooLong

    transcript.duration_ms = 1_500_001
    llm = fake_llm()
    with pytest.raises(SessionTooLong, match="narrower coded_span"):
        await OneshotEngine().run(context(llm), transcript, {"config": "miti"})
    assert llm.received == []


async def test_future_configs_do_not_inherit_miti_specific_caps(configs, transcript):
    transcript.duration_ms = 1_500_001
    llm = fake_llm()
    await OneshotEngine(config="other").run(context(llm), transcript, {"config": "other"})
    assert len(llm.received) == 1
