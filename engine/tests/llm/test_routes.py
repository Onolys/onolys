"""Default routes and presets (constants), the optional routes file, and its validation."""

import pytest

from onolys_engine.errors import ConfigError, InputError
from onolys_engine.llm.routes import (
    Preset,
    Route,
    allowed_presets,
    check_api_keys,
    load_registry,
    resolve_preset,
)

pytestmark = pytest.mark.unit

SONNET = "anthropic/claude-sonnet-5-5"
NEON = "gemini/gemini-4-neon"
HYDROGEN = "gemini/gemini-4-hydrogen"
NAMES = ("cheap", "mid", "strong")
LOW_THINKING = {"reasoning_effort": "low"}

ROUTES_FILE = """
mid:
  litellm_id: vertex_ai/gemini-2.5-pro
  structured_output_mode: json_schema
  caching_mode: none
  extra_params: {}
cheap: {alias: mid}
strong: {alias: mid}
presets:
  default: {routes: {}}
  fast:
    stt: google_chirp3
    routes:
      mid: {litellm_id: vertex_ai/gemini-2.5-flash}
      strong: {alias: cheap}
"""


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for v in ("ROUTES_FILE", "DEFAULT_PRESET", "LLM_RESPONSE_FORMAT"):
        monkeypatch.delenv(v, raising=False)


def test_default_routes_are_the_cheap_mid_strong_gemini_constants():
    routes, extra = resolve_preset()
    assert extra == {} and set(routes) == set(NAMES)
    for r in routes.values():
        assert r.structured_output_mode == "json_object"
        assert r.caching_mode == "provider_implicit"
        assert r.supports_temperature is False
        assert r.api_key_env == "GEMINI_API_KEY"
        assert r.extra_params == LOW_THINKING
    assert routes["cheap"].litellm_id == HYDROGEN
    assert routes["mid"].litellm_id == routes["strong"].litellm_id == NEON
    check_api_keys(routes, env={"GEMINI_API_KEY": "x"})  # the Claude key is not needed


def test_claude_preset_flips_every_route_to_sonnet():
    routes, _ = resolve_preset("claude")
    for name in NAMES:
        r = routes[name]
        assert r.litellm_id == SONNET
        assert r.api_key_env == "ANTHROPIC_API_KEY"
        assert r.caching_mode == "anthropic_ephemeral"
        assert r.supports_temperature is False
        assert (r.max_output_tokens, r.context_tokens, r.timeout_s) == (16000, 1_000_000, 180)
        assert (r.max_concurrency, r.max_retries, r.backoff_s, r.extra_params) == (8, 3, 2, {})
    assert allowed_presets() == ["claude", "default"]


def test_a_routes_file_overrides_only_what_it_defines(tmp_path, monkeypatch):
    f = tmp_path / "routes.yaml"
    f.write_text(ROUTES_FILE)
    monkeypatch.setenv("ROUTES_FILE", str(f))
    routes, _ = resolve_preset()
    mid = routes["mid"]
    assert mid.litellm_id == "vertex_ai/gemini-2.5-pro"
    assert mid.structured_output_mode == "json_schema" and mid.caching_mode == "none"
    assert mid.extra_params == {} and mid.api_key_env is None
    assert routes["cheap"] == routes["strong"] == mid  # aliases
    # the file did not define a `claude` preset, so the constant one is still there
    assert "claude" in allowed_presets()


def test_missing_routes_file_is_a_config_error(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTES_FILE", str(tmp_path / "nope.yaml"))
    with pytest.raises(ConfigError, match="ROUTES_FILE"):
        load_registry()


def test_preset_overrides_merge_into_routes_and_carry_extra_keys(tmp_path, monkeypatch):
    f = tmp_path / "routes.yaml"
    f.write_text(ROUTES_FILE)
    monkeypatch.setenv("ROUTES_FILE", str(f))
    routes, extra = resolve_preset("fast")
    assert extra == {"stt": "google_chirp3"}
    assert routes["mid"].litellm_id == "vertex_ai/gemini-2.5-flash"
    assert routes["mid"].structured_output_mode == "json_schema"  # merged, not replaced
    assert routes["strong"] == routes["cheap"] == routes["mid"]  # aliases follow the override
    assert resolve_preset("default")[0]["mid"].litellm_id == "vertex_ai/gemini-2.5-pro"
    monkeypatch.setenv("DEFAULT_PRESET", "fast")
    assert resolve_preset()[1] == {"stt": "google_chirp3"}


def test_unknown_preset_raises_input_error(monkeypatch):
    with pytest.raises(InputError):
        resolve_preset("nope")
    monkeypatch.setenv("DEFAULT_PRESET", "nope")
    with pytest.raises(InputError):
        resolve_preset()


def test_preset_keeps_unknown_keys_in_extra():
    assert Preset(routes={}, extra={"stt": "x"}).extra == {"stt": "x"}
    assert Preset(routes={}).extra == {}


def test_response_format_env_applies_to_every_route(monkeypatch):
    monkeypatch.setenv("LLM_RESPONSE_FORMAT", "json_schema")
    routes, _ = resolve_preset()
    assert all(r.structured_output_mode == "json_schema" for r in routes.values())


def test_check_api_keys_names_the_missing_variable():
    routes, _ = resolve_preset()
    with pytest.raises(ConfigError, match="GEMINI_API_KEY"):
        check_api_keys(routes, env={})
    check_api_keys({"g": Route(litellm_id="vertex_ai/g")}, env={})  # no api_key_env: no check


@pytest.mark.parametrize(
    "body",
    [
        "mid: {litellm_id: a, structured_output_mode: tool}",
        "mid: {litellm_id: a, caching_mode: weird}",
        "mid: {alias: nope}",
        "mid: {alias: strong}\nstrong: {alias: mid}",
        "mid: {litellm_id: a, bogus: 1}",
        "mid: {max_retries: 1}",
        "mid: {litellm_id: a}\npresets: {p: {routes: {zzz: {timeout_s: 1}}}}",
    ],
)
def test_invalid_routes_files_are_rejected(tmp_path, body):
    f = tmp_path / "r.yaml"
    f.write_text(body)
    with pytest.raises(ConfigError):
        load_registry(f, env={})
