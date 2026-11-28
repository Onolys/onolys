import hashlib

import pytest

from onolys_engine.llm.routes import Route
from onolys_engine.scoring.provenance import (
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
        {"input_tokens": 10, "output_tokens": 4, "cache_read_tokens": 3, "cache_write_tokens": 2},
        {"input_tokens": 1, "output_tokens": 1, "cache_read_tokens": 0, "cache_write_tokens": 0},
    ]
    u = usage_of(rows)
    assert (u.calls, u.input_tokens, u.output_tokens) == (2, 11, 5)
    assert (u.cache_read_tokens, u.cache_write_tokens) == (3, 2)
    assert usage_of([]).calls == 0
