import json
from dataclasses import asdict
from pathlib import Path

import pytest
from helpers.config import CONFIG_ROOT

from onolys_engine.implementation.llm.models import load_models
from onolys_engine.implementation.llm.routes import load_registry, resolve_preset
from onolys_engine.implementation.utils.errors import ConfigError

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("environment", ["staging", "prod"])
def test_shipped_routes_and_non_test_presets_match_model_capabilities(environment):
    registry = load_registry(CONFIG_ROOT / environment / "routes.yaml", env={})
    models = load_models(CONFIG_ROOT / "models.yaml")
    known = {
        f"{model.provider}/{tier_id}": (model, tier)
        for model in models.values()
        for tier_id, tier in model.tiers.items()
    }
    for preset in registry.presets:
        if preset.startswith("test-"):
            continue
        routes, _ = resolve_preset(preset, registry, {})
        for route in routes.values():
            model, tier = known[route.litellm_id]
            effort = route.extra_params.get("reasoning_effort")
            if effort is not None:
                assert effort in tier.efforts
            assert route.max_output_tokens <= model.max_output_tokens


def test_llm_override_without_models_file_names_models_file(monkeypatch):
    monkeypatch.delenv("ROUTES_FILE", raising=False)
    monkeypatch.delenv("MODELS_FILE", raising=False)
    with pytest.raises(ConfigError, match="ROUTES_FILE"):
        load_registry(env={"LLM_PROVIDER": "anthropic", "LLM_MODEL": "x"})


SNAPSHOT = Path(__file__).resolve().parents[2] / "snapshots" / "resolved_routes.json"


@pytest.mark.parametrize("environment", ["staging", "prod"])
def test_resolved_routes_and_presets_match_the_recorded_snapshot(environment):
    """Pins each environment's effective routes and presets (taken before the shared base file)."""
    registry = load_registry(CONFIG_ROOT / environment / "routes.yaml", env={})
    presets = {}
    for name in sorted(registry.presets):
        routes, extra = resolve_preset(name, registry, {})
        presets[name] = {"routes": {k: asdict(v) for k, v in routes.items()}, "extra": extra}
    actual = {
        "routes": {k: asdict(v) for k, v in registry.routes().items()},
        "presets": presets,
    }
    assert actual == json.loads(SNAPSHOT.read_text())[environment]


def test_prod_text_routes_default_to_claude_sonnet():
    """Prod's cheap/mid/strong routes resolve to Claude Sonnet 5.5 with the Anthropic key."""
    routes = load_registry(CONFIG_ROOT / "prod" / "routes.yaml", env={}).routes()
    for name in ("cheap", "mid", "strong"):
        assert routes[name].litellm_id == "anthropic/claude-sonnet-5-5"
        assert routes[name].api_key_env == "ANTHROPIC_API_KEY"
