from dataclasses import FrozenInstanceError

import pytest
import yaml
from helpers.config import CONFIG_ROOT

from onolys_engine import make_model_client
from onolys_engine.implementation.llm.models import load_models, models_path
from onolys_engine.implementation.utils.errors import ConfigError

pytestmark = pytest.mark.unit


def config():
    return {
        "version": 1,
        "models": {
            "claude": {
                "label": "Claude",
                "provider": "anthropic",
                "kind": "chat",
                "api_key_env": "ANTHROPIC_API_KEY",
                "caching_mode": "anthropic_ephemeral",
                "supports_temperature": False,
                "context_tokens": 1000000,
                "max_output_tokens": 128000,
                "tiers": {"sonnet": {"efforts": ["low", "high"], "default_effort": "high"}},
            }
        },
    }


def write_config(path, data=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(config() if data is None else data))
    return path


def test_load_valid_models(tmp_path):
    models = load_models(write_config(tmp_path / "models.yaml"))
    model = models["claude"]
    assert model.provider == "anthropic"
    assert model.kind == "chat"
    assert model.max_concurrency is None
    assert model.api_key_env == "ANTHROPIC_API_KEY"
    assert model.caching_mode == "anthropic_ephemeral"
    assert model.supports_temperature is False
    assert (model.context_tokens, model.max_output_tokens) == (1000000, 128000)
    tier = model.tiers["sonnet"]
    assert tier.efforts == ("low", "high")
    assert tier.default_effort == "high"
    with pytest.raises(FrozenInstanceError):
        model.label = "Changed"
    with pytest.raises(FrozenInstanceError):
        tier.default_effort = "low"


@pytest.mark.parametrize("efforts", [[], ["unknown"], "low", None])
def test_reject_empty_or_invalid_efforts(tmp_path, efforts):
    data = config()
    data["models"]["claude"]["tiers"]["sonnet"]["efforts"] = efforts
    with pytest.raises(ConfigError, match="efforts"):
        load_models(write_config(tmp_path / "models.yaml", data))


def test_reject_default_missing_from_efforts(tmp_path):
    data = config()
    data["models"]["claude"]["tiers"]["sonnet"]["default_effort"] = "medium"
    with pytest.raises(ConfigError, match="default_effort"):
        load_models(write_config(tmp_path / "models.yaml", data))


@pytest.mark.parametrize("field", ["context_tokens", "max_output_tokens", "max_concurrency"])
@pytest.mark.parametrize("value", [0, -1, True, 1.5, "100"])
def test_require_positive_integers(tmp_path, field, value):
    data = config()
    data["models"]["claude"][field] = value
    with pytest.raises(ConfigError, match=field):
        load_models(write_config(tmp_path / "models.yaml", data))


@pytest.mark.parametrize("kind", [None, "embedding", ["chat"]])
def test_model_kind_must_be_chat_or_classifier(tmp_path, kind):
    data = config()
    entry = data["models"]["claude"]
    if kind is None:
        del entry["kind"]
    else:
        entry["kind"] = kind
    with pytest.raises(ConfigError, match="kind"):
        load_models(write_config(tmp_path / "models.yaml", data))


def test_reject_duplicate_tier_ids_across_models(tmp_path):
    data = config()
    data["models"]["other"] = dict(data["models"]["claude"])
    with pytest.raises(ConfigError, match="duplicate.*sonnet"):
        load_models(write_config(tmp_path / "models.yaml", data))


def test_models_file_env_and_explicit_path_precedence(tmp_path, monkeypatch):
    env_file = write_config(tmp_path / "env.yaml")
    monkeypatch.setenv("MODELS_FILE", str(env_file))
    assert load_models()["claude"].label == "Claude"
    explicit = config()
    explicit["models"]["claude"]["label"] = "Explicit"
    assert load_models(write_config(tmp_path / "explicit.yaml", explicit))["claude"].label == "Explicit"


def test_default_path_next_to_routes_environment_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("MODELS_FILE", raising=False)
    monkeypatch.setenv("ROUTES_FILE", str(tmp_path / "config" / "staging" / "routes.yaml"))
    write_config(tmp_path / "config" / "models.yaml")
    assert load_models()["claude"].provider == "anthropic"


@pytest.mark.parametrize("data", [[], {}, {"version": 2, "models": {}}, {"version": 1, "models": []}])
def test_reject_malformed_schema(tmp_path, data):
    with pytest.raises(ConfigError):
        load_models(write_config(tmp_path / "models.yaml", data))


def test_missing_or_invalid_yaml_is_config_error(tmp_path):
    with pytest.raises(ConfigError):
        load_models(tmp_path / "missing.yaml")
    path = tmp_path / "broken.yaml"
    path.write_text("models: [")
    with pytest.raises(ConfigError):
        load_models(path)


def test_real_config_matches_model_picker_brief():
    models = load_models(CONFIG_ROOT / "models.yaml")
    assert {model.id for model in models.values() if model.kind == "chat"} == {
        "claude", "gemini", "openai",
    }
    claude = models["claude"]
    assert (claude.label, claude.provider, claude.api_key_env) == ("Claude", "anthropic", "ANTHROPIC_API_KEY")
    assert (claude.context_tokens, claude.max_output_tokens, claude.supports_temperature) == (1000000, 128000, False)
    assert claude.caching_mode == "anthropic_ephemeral"
    assert {k: (t.efforts, t.default_effort) for k, t in claude.tiers.items()} == {
        "claude-opus-5-5": (("low", "medium", "high", "max"), "medium"),
        "claude-sonnet-5-5": (("low", "medium", "high", "max"), "high"),
        "claude-haiku-5-5": (("low", "medium", "high", "max"), "medium"),
    }
    gemini = models["gemini"]
    assert (gemini.label, gemini.provider, gemini.api_key_env) == ("Gemini", "gemini", "GEMINI_API_KEY")
    assert (gemini.context_tokens, gemini.max_output_tokens, gemini.supports_temperature) == (1048576, 65536, False)
    assert gemini.caching_mode == "provider_implicit"
    assert {k: (t.efforts, t.default_effort) for k, t in gemini.tiers.items()} == {
        f"gemini-4-{name}": (("low", "medium", "high"), default)
        for name, default in [("carbon", "medium"), ("neon", "high"), ("hydrogen", "high"), ("argon", "medium")]
    }


def test_openai_catalog_supported_efforts_and_limits():
    model = load_models(CONFIG_ROOT / "models.yaml")["openai"]
    assert (model.label, model.provider, model.api_key_env) == ("OpenAI", "openai", "OPENAI_API_KEY")
    assert (model.context_tokens, model.max_output_tokens) == (1050000, 128000)
    assert model.supports_temperature is False and model.caching_mode == "provider_implicit"
    assert {k: (t.efforts, t.default_effort) for k, t in model.tiers.items()} == {
        "gpt-6.1-sol": (("low", "medium", "high", "xhigh", "max"), "medium"),
        "gpt-6.1-terra": (("none", "low", "medium", "high", "xhigh", "max"), "medium"),
        "gpt-6-luna": (("none", "low", "medium", "high", "xhigh", "max"), "medium"),
    }


def test_typesafe_catalog_pins_the_classifier_tier():
    model = load_models(CONFIG_ROOT / "models.yaml")["typesafe"]
    assert (model.label, model.provider, model.api_key_env) == (
        "TypeSafe Jev", "typesafe", "TYPESAFE_API_KEY",
    )
    assert model.kind == "classifier"
    assert model.caching_mode == "none" and model.supports_temperature is False
    assert (model.context_tokens, model.max_output_tokens, model.max_concurrency) == (65536, 1024, 25)
    assert list(model.tiers) == ["jev-1.14.0"]
    tier = model.tiers["jev-1.14.0"]
    assert tier.efforts == ("none",) and tier.default_effort == "none"


def test_no_models_file_and_no_routes_file_is_a_config_error(monkeypatch):
    monkeypatch.delenv("MODELS_FILE", raising=False)
    monkeypatch.delenv("ROUTES_FILE", raising=False)
    with pytest.raises(ConfigError, match="MODELS_FILE"):
        load_models()
    with pytest.raises(ConfigError, match="MODELS_FILE"):
        models_path({})


def test_combo_route_uses_model_capabilities_and_preserves_execution_policy(tmp_path):
    from onolys_engine import Route
    from onolys_engine.support import route_for_combo

    model = load_models(write_config(tmp_path / "models.yaml"))["claude"]
    base = Route(
        litellm_id="openai/old", max_output_tokens=2000, timeout_s=20,
        structured_output_mode="json_schema", max_concurrency=2, max_retries=1,
        backoff_s=0.5, extra_params={"reasoning_effort": "low", "seed": 7},
    )
    result = route_for_combo(base, model, "sonnet", "high")
    assert result.litellm_id == "anthropic/sonnet"
    assert result.api_key_env == "ANTHROPIC_API_KEY"
    assert result.caching_mode == "anthropic_ephemeral"
    assert result.supports_temperature is False
    assert (result.context_tokens, result.max_output_tokens, result.timeout_s) == (
        1000000, 128000, 600,
    )
    assert (result.structured_output_mode, result.max_concurrency,
            result.max_retries, result.backoff_s) == ("json_schema", 2, 1, 0.5)
    assert result.extra_params == {"reasoning_effort": "high", "seed": 7}
    assert base.litellm_id == "openai/old" and base.max_output_tokens == 2000
    assert base.extra_params == {"reasoning_effort": "low", "seed": 7}


def test_chat_combo_route_uses_model_concurrency_when_configured(tmp_path):
    from onolys_engine import Route
    from onolys_engine.support import route_for_combo

    data = config()
    data["models"]["claude"]["max_concurrency"] = 6
    model = load_models(write_config(tmp_path / "models.yaml", data))["claude"]
    base = Route(litellm_id="openai/old", max_concurrency=2)
    result = route_for_combo(base, model, "sonnet", "high")
    assert result.max_concurrency == 6
    assert result.extra_params == {"reasoning_effort": "high"}


def test_classifier_combo_uses_model_concurrency_and_drops_reasoning_effort():
    from onolys_engine import Route
    from onolys_engine.support import route_for_combo

    model = load_models(CONFIG_ROOT / "models.yaml")["typesafe"]
    base = Route(
        litellm_id="openai/old", max_concurrency=2,
        extra_params={"reasoning_effort": "low", "seed": 7},
    )
    result = route_for_combo(base, model, "jev-1.14.0", "none")
    assert result.litellm_id == "typesafe/jev-1.14.0"
    assert result.max_concurrency == 25
    assert result.extra_params == {"seed": 7}
    assert base.extra_params == {"reasoning_effort": "low", "seed": 7}


@pytest.mark.parametrize("tier,effort", [("missing", "high"), ("sonnet", "medium")])
def test_combo_route_rejects_unknown_tier_or_unsupported_effort(tmp_path, tier, effort):
    from onolys_engine import InputError, Route
    from onolys_engine.support import route_for_combo

    model = load_models(write_config(tmp_path / "models.yaml"))["claude"]
    with pytest.raises(InputError):
        route_for_combo(Route(litellm_id="openai/old"), model, tier, effort)


def test_model_client_binds_only_the_selected_route_and_uses_its_default_effort(tmp_path, monkeypatch):
    source = write_config(tmp_path / "models.yaml")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        make_model_client("anthropic/sonnet", models_path=source)

    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture")
    client = make_model_client("anthropic/sonnet", models_path=source)
    assert list(client.routes) == ["anthropic/sonnet"]
    route = client.routes["anthropic/sonnet"]
    assert route.litellm_id == "anthropic/sonnet"
    assert route.extra_params == {"reasoning_effort": "high"}

    with pytest.raises(ConfigError, match="unknown model"):
        make_model_client("anthropic/missing", models_path=source)
