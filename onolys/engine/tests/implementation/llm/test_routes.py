"""The required routes file, its presets and its validation."""

import pytest
from helpers.config import ROUTES_FILE

from onolys_engine.implementation.llm.routes import (
    Preset,
    Route,
    allowed_presets,
    check_api_keys,
    load_registry,
    resolve_preset,
)
from onolys_engine.implementation.utils.errors import ConfigError, InputError

pytestmark = pytest.mark.unit

SONNET = "anthropic/claude-sonnet-5-5"
NEON = "gemini/gemini-4-neon"
HYDROGEN = "gemini/gemini-4-hydrogen"
NAMES = ("cheap", "mid", "strong")

ROUTES_TEXT = """
mid:
  litellm_id: vertex_ai/gemini-2.5-pro
  structured_output_mode: json_schema
  caching_mode: none
  extra_params: {}
presets:
  default: {routes: {}}
  fast:
    stt: google_chirp3
    routes:
      mid: {litellm_id: vertex_ai/gemini-2.5-flash}
"""


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for v in ("ROUTES_FILE", "DEFAULT_PRESET"):
        monkeypatch.delenv(v, raising=False)


@pytest.fixture
def staging(monkeypatch):
    monkeypatch.setenv("ROUTES_FILE", str(ROUTES_FILE))


def test_a_routes_file_is_required():
    with pytest.raises(ConfigError, match="ROUTES_FILE"):
        load_registry()
    with pytest.raises(ConfigError, match="ROUTES_FILE"):
        resolve_preset()
    with pytest.raises(ConfigError, match="ROUTES_FILE"):
        allowed_presets()


def test_the_argument_wins_over_the_environment(tmp_path, monkeypatch):
    f = tmp_path / "routes.yaml"
    f.write_text(ROUTES_TEXT)
    monkeypatch.setenv("ROUTES_FILE", str(tmp_path / "nope.yaml"))
    assert load_registry(f, env={}).raw_routes["mid"]["litellm_id"] == "vertex_ai/gemini-2.5-pro"


def test_staging_routes_default_preset_runs_every_route_on_sonnet(staging):
    routes, extra = resolve_preset()
    assert extra == {} and set(routes) == set(NAMES)
    for r in routes.values():
        assert r.litellm_id == SONNET
        assert r.api_key_env == "ANTHROPIC_API_KEY"
        assert r.caching_mode == "anthropic_ephemeral"
        assert r.supports_temperature is False
    check_api_keys(routes, env={"ANTHROPIC_API_KEY": "x"})  # the Gemini key is not needed
    assert {"default", "claude", "test-broken-llm"} <= set(allowed_presets())


def test_a_routes_file_defines_its_routes_without_hidden_defaults(tmp_path):
    f = tmp_path / "routes.yaml"
    f.write_text(ROUTES_TEXT)
    registry = load_registry(f, env={})
    assert set(registry.raw_routes) == {"mid"}
    assert allowed_presets(registry) == ["default", "fast"]
    mid = registry.routes()["mid"]
    assert mid.litellm_id == "vertex_ai/gemini-2.5-pro"
    assert mid.structured_output_mode == "json_schema" and mid.caching_mode == "none"
    assert mid.extra_params == {} and mid.api_key_env is None


def test_missing_routes_file_is_a_config_error(tmp_path, monkeypatch):
    monkeypatch.setenv("ROUTES_FILE", str(tmp_path / "nope.yaml"))
    with pytest.raises(ConfigError, match="ROUTES_FILE"):
        load_registry()


def test_preset_overrides_merge_into_routes_and_carry_extra_keys(tmp_path, monkeypatch):
    f = tmp_path / "routes.yaml"
    f.write_text(ROUTES_TEXT)
    monkeypatch.setenv("ROUTES_FILE", str(f))
    routes, extra = resolve_preset("fast")
    assert extra == {"stt": "google_chirp3"}
    assert routes["mid"].litellm_id == "vertex_ai/gemini-2.5-flash"
    assert routes["mid"].structured_output_mode == "json_schema"  # merged, not replaced
    assert resolve_preset("default")[0]["mid"].litellm_id == "vertex_ai/gemini-2.5-pro"
    monkeypatch.setenv("DEFAULT_PRESET", "fast")
    assert resolve_preset()[1] == {"stt": "google_chirp3"}


def test_unknown_preset_raises_input_error(staging, monkeypatch):
    with pytest.raises(InputError):
        resolve_preset("nope")
    monkeypatch.setenv("DEFAULT_PRESET", "nope")
    with pytest.raises(InputError):
        resolve_preset()


def test_preset_keeps_unknown_keys_in_extra():
    assert Preset(routes={}, extra={"stt": "x"}).extra == {"stt": "x"}
    assert Preset(routes={}).extra == {}


def test_check_api_keys_names_the_missing_variable(staging):
    routes, _ = resolve_preset()
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        check_api_keys(routes, env={})
    check_api_keys({"g": Route(litellm_id="vertex_ai/g")}, env={})  # no api_key_env: no check


@pytest.mark.parametrize(
    "body",
    [
        "mid: {litellm_id: a, structured_output_mode: tool}",
        "mid: {litellm_id: a, caching_mode: weird}",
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


def test_extends_lays_the_file_over_a_shared_base(tmp_path):
    (tmp_path / "base.yaml").write_text(
        "cheap: {litellm_id: a/one, api_key_env: K, max_retries: 5}\n"
        "mid: {litellm_id: a/two}\n"
        "presets:\n  default: {routes: {}}\n  fast: {routes: {mid: {litellm_id: a/fast}}}\n"
    )
    f = tmp_path / "env" / "routes.yaml"
    f.parent.mkdir()
    f.write_text(
        "extends: ../base.yaml\n"
        "cheap: {litellm_id: b/one}\n"
        "presets:\n  fast: {routes: {mid: {litellm_id: b/fast}}}\n  extra: {routes: {}}\n"
    )
    registry = load_registry(f, env={})
    assert registry.raw_routes["cheap"] == {"litellm_id": "b/one", "api_key_env": "K", "max_retries": 5}
    assert registry.raw_routes["mid"] == {"litellm_id": "a/two"}
    assert sorted(registry.presets) == ["default", "extra", "fast"]
    assert registry.presets["fast"].routes == {"mid": {"litellm_id": "b/fast"}}


@pytest.mark.parametrize(
    "text,match",
    [
        ("extends: missing.yaml\n", "is not a file"),
        ("extends: 3\n", "must be a path"),
        ("extends: chain.yaml\n", "may not use"),
    ],
)
def test_extends_rejects_a_bad_base(tmp_path, text, match):
    (tmp_path / "chain.yaml").write_text("extends: base.yaml\n")
    f = tmp_path / "routes.yaml"
    f.write_text(text)
    with pytest.raises(ConfigError, match=match):
        load_registry(f, env={})
