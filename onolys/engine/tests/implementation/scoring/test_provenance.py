import hashlib
import json

import pytest
from pydantic import ValidationError

from onolys_engine.implementation.llm.routes import Route
from onolys_engine.implementation.scoring.provenance import (
    PackFacts,
    RunInfo,
    RunUsage,
    SpanInfo,
    SttRun,
    code_version,
    hash_files,
    provider_of,
    route_facts,
    usage_of,
)

pytestmark = pytest.mark.unit

SECRET = "sk-ant-SECRETVALUE"


def _route(**kw):
    return Route(litellm_id="anthropic/claude-sonnet-5-5", api_key_env="ANTHROPIC_API_KEY", **kw)


def test_hash_files_concatenates_in_order(tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_bytes(b"one")
    b.write_bytes(b"two")
    assert hash_files([a, b]) == hashlib.sha256(b"onetwo").hexdigest()[:16]
    assert hash_files([b, a]) != hash_files([a, b])
    assert hash_files([a], length=8) == hashlib.sha256(b"one").hexdigest()[:8]


def test_hash_files_ignores_only_the_yaml_loader_header(tmp_path):
    path = tmp_path / "config.yaml"
    header = b"# Loaded by example.config:load_config -> Config\n"
    payload = b"key: value\n# A substantive comment\n" + header
    path.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()[:16]
    assert hash_files([path]) == expected

    path.write_bytes(header + payload)
    assert hash_files([path]) == expected

    for changed in (
        b"key: changed\n# A substantive comment\n" + header,
        b"key: value\n# An edited comment\n" + header,
        b"key: value\n# A substantive comment\n",
    ):
        path.write_bytes(header + changed)
        assert hash_files([path]) != expected

    other = path.with_suffix(".md")
    other.write_bytes(header + payload)
    assert hash_files([other]) == hashlib.sha256(header + payload).hexdigest()[:16]


def test_provider_from_prefix():
    assert provider_of("anthropic/claude-x") == "anthropic"
    assert provider_of("vertex_ai/gemini-2") == "vertex_ai"
    assert provider_of("bare-model") == "unknown"


def test_route_facts_temperature_and_params_hash(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)
    f = route_facts(_route())
    assert f.provider == "anthropic" and f.temperature_effective == 0.0
    assert f.structured_output_mode == "json_object"
    assert route_facts(_route(supports_temperature=False)).temperature_effective is None
    assert f.params_hash == route_facts(_route()).params_hash
    assert f.params_hash != route_facts(_route(max_output_tokens=1)).params_hash
    assert SECRET not in f.model_dump_json()


def test_code_version_from_env(monkeypatch):
    monkeypatch.setenv("GIT_SHA", "abc123")
    assert code_version() == "abc123"
    monkeypatch.delenv("GIT_SHA")
    assert code_version() == "unknown"


def test_usage_of_sums_metrics_records():
    rows = [
        {"input_tokens": 10, "output_tokens": 4, "cache_read_tokens": 3, "cache_write_tokens": 2,
         "cost_usd": 0.5},
        {"input_tokens": 1, "output_tokens": 1, "cache_read_tokens": 0, "cache_write_tokens": 0,
         "cost_usd": 0.25},
    ]
    u = usage_of(rows)
    assert u.cost_usd == 0.75
    assert usage_of([*rows, {**rows[0], "cost_usd": None}]).cost_usd is None
    assert (u.calls, u.input_tokens, u.output_tokens) == (2, 11, 5)
    assert (u.cache_read_tokens, u.cache_write_tokens) == (3, 2)
    assert usage_of([]).calls == 0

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
    whole = SpanInfo(mode="whole", duration_s=1205).model_dump()
    assert whole == {"mode": "whole", "duration_s": 1205}
    explicit = SpanInfo(mode="explicit", start_turn=0, end_turn=10).model_dump()
    assert explicit["start_turn"] == 0 and "start_ms" not in explicit
