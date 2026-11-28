"""Run-provenance models hold no text and no key values."""

import json

import pytest
from pydantic import ValidationError

from onolys_engine.llm.routes import Route
from onolys_engine.models.run_info import PackFacts, RunInfo, RunUsage, SpanInfo, SttRun
from onolys_engine.scoring.provenance import code_version, route_facts

pytestmark = pytest.mark.unit

SECRET = "sk-ant-SECRETVALUE"


def _route(**kw):
    return Route(litellm_id="anthropic/claude-sonnet-5-5", api_key_env="ANTHROPIC_API_KEY", **kw)


def test_run_info_validates_and_has_no_text_or_key(monkeypatch):
    monkeypatch.setenv("GIT_SHA", "abc123")
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)
    stt = SttRun(provider="google", model="chirp_3", language_requested="auto", adapter_version="1")
    ri = RunInfo(
        engine="miti",
        code_version=code_version(),
        preset="default",
        routes={"mid": route_facts(_route())},
        stt=stt,
        pack=PackFacts(id="p", version="1", hash="h"),
        prompt_hashes={"atomize": "0123456789abcdef"},
        usage=RunUsage(calls=2, input_tokens=5),
    )
    dumped = json.loads(ri.model_dump_json())
    assert dumped["code_version"] == "abc123" and dumped["n_runs"] == 1
    assert set(dumped["routes"]["mid"]) == {
        "litellm_id", "provider", "structured_output_mode", "temperature_effective", "params_hash",
    }
    assert SECRET not in json.dumps(dumped)
    assert RunInfo.model_validate(dumped) == ri
    with pytest.raises(ValidationError):
        RunInfo.model_validate({**dumped, "text": "x"})


def test_stt_run_required_fields():
    r = SttRun(provider="google", model="chirp_3", language_requested="auto", adapter_version="1")
    assert r.location is None and r.language_detected is None
    with pytest.raises(ValidationError):
        SttRun(provider="p", model="m")  # type: ignore[call-arg]


def test_whole_session_span_info_leaves_out_range_bounds():
    whole = SpanInfo(mode="whole", duration_s=1205, seed="s").model_dump()
    assert whole == {"mode": "whole", "duration_s": 1205, "seed": "s"}
    explicit = SpanInfo(mode="explicit", start_turn=0, end_turn=10, seed="s").model_dump()
    assert explicit["start_turn"] == 0 and "start_ms" not in explicit
