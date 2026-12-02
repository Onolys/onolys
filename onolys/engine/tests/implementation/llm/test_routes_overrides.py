"""LLM_PROVIDER / LLM_MODEL / LLM_EFFORT overrides of the text routes."""

import pytest
import yaml
from helpers.config import CONFIG_ROOT, ROUTES_FILE

from onolys_engine.implementation.llm.models import load_models
from onolys_engine.implementation.llm.routes import load_registry, output_timeout_s, resolve_preset
from onolys_engine.implementation.utils.errors import ConfigError

pytestmark = pytest.mark.unit

MODELS = CONFIG_ROOT / "models.yaml"
TEXT = ("cheap", "mid", "strong")
MODEL_MAX = {
    f"{m.provider}/{t}": m.max_output_tokens for m in load_models(MODELS).values() for t in m.tiers
}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for v in ("ROUTES_FILE", "DEFAULT_PRESET", "MODELS_FILE"):
        monkeypatch.delenv(v, raising=False)


def routes(env, preset="default", file=ROUTES_FILE):
    env = {"MODELS_FILE": str(MODELS), **env}
    return resolve_preset(preset, load_registry(file, env=env), env)[0]


@pytest.fixture(scope="module")
def baseline():
    return routes({})


@pytest.mark.parametrize("env", [{}, {"LLM_PROVIDER": "", "LLM_MODEL": ""}])
def test_unset_or_empty_is_ignored(env, baseline):
    assert routes(env) == baseline


@pytest.mark.parametrize(
    "env",
    [
        {"LLM_PROVIDER": "gemini"},
        {"LLM_MODEL": "gemini-4-neon"},
        {"LLM_PROVIDER": "gemini", "LLM_MODEL": ""},
        {"LLM_PROVIDER": "", "LLM_MODEL": "gemini-4-neon"},
    ],
)
def test_one_of_two_is_a_config_error(env):
    with pytest.raises(ConfigError, match="LLM_PROVIDER and LLM_MODEL"):
        routes(env)


def test_provider_and_model_without_a_models_file_name_it(tmp_path):
    routes_file = tmp_path / "env" / "routes.yaml"
    routes_file.parent.mkdir()
    routes_file.write_text(f"extends: {CONFIG_ROOT / 'routes-base.yaml'}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="MODELS_FILE"):
        load_registry(routes_file, env={"LLM_PROVIDER": "anthropic", "LLM_MODEL": "x"})


def test_unknown_provider():
    with pytest.raises(ConfigError, match="LLM_PROVIDER='unknown'"):
        routes({"LLM_PROVIDER": "unknown", "LLM_MODEL": "gpt-5"})


def test_classifier_cannot_override_text_routes():
    with pytest.raises(ConfigError, match="classifier"):
        routes({"LLM_PROVIDER": "typesafe", "LLM_MODEL": "jev-1.14.0"})


@pytest.mark.parametrize(
    "provider,model",
    [("gemini", "nope"), ("anthropic", "gemini-4-neon"), ("gemini", "claude-sonnet-5-5")],
)
def test_unknown_model_or_wrong_provider(provider, model):
    with pytest.raises(ConfigError, match="LLM_MODEL"):
        routes({"LLM_PROVIDER": provider, "LLM_MODEL": model})


def test_provider_and_model_rewrite_every_text_route(baseline):
    r = routes({"LLM_PROVIDER": "anthropic", "LLM_MODEL": "claude-haiku-5-5"})
    for name in TEXT:
        assert r[name].litellm_id == "anthropic/claude-haiku-5-5"
        assert r[name].api_key_env == "ANTHROPIC_API_KEY"
        assert r[name].caching_mode == "anthropic_ephemeral"
        assert r[name].extra_params == baseline[name].extra_params


@pytest.mark.parametrize("effort", ["low", "medium", "high"])
def test_effort_sets_reasoning_effort_and_never_lowers_cap_or_timeout(effort, baseline):
    r = routes({"LLM_EFFORT": effort})
    for name in TEXT:
        assert r[name].extra_params["reasoning_effort"] == effort
        assert r[name].litellm_id == baseline[name].litellm_id
        assert r[name].max_output_tokens >= baseline[name].max_output_tokens
        assert r[name].timeout_s >= baseline[name].timeout_s


@pytest.mark.parametrize("effort", ["high"])
def test_high_effort_raises_output_cap_and_timeout_to_the_models_own_max(effort, baseline):
    for name, route in routes({"LLM_EFFORT": effort}).items():
        assert route.max_output_tokens == MODEL_MAX[route.litellm_id] > baseline[name].max_output_tokens
        assert route.timeout_s == output_timeout_s(route.max_output_tokens)


def test_effort_none_on_a_model_that_supports_it_uses_its_own_max_output():
    env = {"LLM_PROVIDER": "openai", "LLM_MODEL": "gpt-6.1-terra", "LLM_EFFORT": "none"}
    for route in routes(env).values():
        assert route.max_output_tokens == MODEL_MAX[route.litellm_id]


@pytest.mark.parametrize(
    "tier,effort",
    [("gpt-6.1-sol", "xhigh"), ("gpt-6.1-terra", "none"), ("gpt-6-luna", "max")],
)
def test_openai_deployment_override(tier, effort):
    out = routes({"LLM_PROVIDER": "openai", "LLM_MODEL": tier, "LLM_EFFORT": effort})
    for name in TEXT:
        assert out[name].litellm_id == f"openai/{tier}"
        assert out[name].api_key_env == "OPENAI_API_KEY"
        assert out[name].caching_mode == "provider_implicit"
        assert out[name].extra_params["reasoning_effort"] == effort


def test_effort_not_supported_by_the_selected_model_is_rejected():
    with pytest.raises(ConfigError, match="LLM_EFFORT.*max"):
        routes({"LLM_PROVIDER": "gemini", "LLM_MODEL": "gemini-4-neon", "LLM_EFFORT": "max"})
    with pytest.raises(ConfigError, match="LLM_EFFORT.*none"):
        routes({"LLM_PROVIDER": "openai", "LLM_MODEL": "gpt-6.1-sol", "LLM_EFFORT": "none"})


@pytest.mark.parametrize(
    "effort", ["LOW", "High", " high", "high\n", "ultra", "low,EVIL=1", "low\nEVIL=1"]
)
def test_invalid_effort_is_rejected(effort):
    with pytest.raises(ConfigError, match="LLM_EFFORT"):
        routes({"LLM_EFFORT": effort})


def test_empty_effort_is_ignored(baseline):
    assert routes({"LLM_EFFORT": ""}) == baseline


@pytest.mark.parametrize(
    "field,value",
    [
        ("LLM_PROVIDER", "anthropic\n"),
        ("LLM_MODEL", "claude-sonnet-5-5\n"),
        ("LLM_MODEL", "claude-sonnet-5-5,EVIL=1"),
    ],
)
def test_values_unsafe_for_deployment_are_rejected(field, value):
    env = {"LLM_PROVIDER": "anthropic", "LLM_MODEL": "claude-sonnet-5-5", field: value}
    with pytest.raises(ConfigError):
        routes(env)


def test_a_preset_wins_over_the_env_override(tmp_path):
    source = tmp_path / "routes.yaml"
    data = yaml.safe_load(ROUTES_FILE.read_text(encoding="utf-8"))
    data["extends"] = str(CONFIG_ROOT / "routes-base.yaml")
    data["presets"] = {
        "default": {"routes": {}},
        "broken": {"routes": {"mid": {"litellm_id": "gemini/does-not-exist-0"}}},
    }
    source.write_text(yaml.safe_dump(data))
    env = {"LLM_PROVIDER": "anthropic", "LLM_MODEL": "claude-sonnet-5-5"}
    assert routes(env, file=source)["mid"].litellm_id == "anthropic/claude-sonnet-5-5"
    assert routes(env, "broken", source)["mid"].litellm_id == "gemini/does-not-exist-0"
    assert routes(env, "broken", source)["cheap"].litellm_id == "anthropic/claude-sonnet-5-5"


def test_effort_keeps_other_extra_params(tmp_path):
    source = tmp_path / "routes.yaml"
    data = yaml.safe_load(ROUTES_FILE.read_text(encoding="utf-8"))
    data["extends"] = str(CONFIG_ROOT / "routes-base.yaml")
    data["cheap"] = {
        "litellm_id": "gemini/gemini-4-hydrogen",
        "extra_params": {"reasoning_effort": "low", "other": 42},
    }
    source.write_text(yaml.safe_dump(data))
    r = routes({"LLM_EFFORT": "medium"}, file=source)
    assert r["cheap"].extra_params == {"reasoning_effort": "medium", "other": 42}
