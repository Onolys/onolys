from pathlib import Path

import pytest

from onolys_engine.errors import ConfigError
from onolys_engine.llm.models import load_models
from onolys_engine.llm.routes import load_registry, resolve_preset

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("environment", ["staging", "prod"])
def test_shipped_routes_and_non_test_presets_match_model_capabilities(environment):
    registry = load_registry(ROOT / f"config/{environment}/routes.yaml", env={})
    models = load_models(ROOT / "config/models.yaml")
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
    with pytest.raises(ConfigError, match="MODELS_FILE"):
        load_registry(env={"LLM_PROVIDER": "anthropic", "LLM_MODEL": "x"})
