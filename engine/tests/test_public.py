"""Public helpers meant for deployment tooling."""

import pytest
from helpers.config import CONFIG_ROOT

from onolys_engine import ConfigError, validate_llm_config

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "provider,model,effort,valid",
    [
        ("", "", "", True),
        ("", "", "max", True),
        ("anthropic", "claude-sonnet-5-5", "high", True),
        ("gemini", "gemini-4-neon", "medium", True),
        ("openai", "gpt-6.1-sol", "xhigh", True),
        ("openai", "gpt-6.1-terra", "none", True),
        ("openai", "gpt-6-luna", "max", True),
        ("openai", "gpt-6.1-sol", "none", False),
        ("gemini", "gemini-4-neon", "max", False),
        ("anthropic", "gemini-4-neon", "low", False),
        ("anthropic", "missing", "low", False),
        ("anthropic", "", "low", False),
        ("", "claude-sonnet-5-5", "low", False),
        ("", "", "HIGH", False),
        ("", "", "low\nEVIL=1", False),
        ("anthropic\n", "claude-sonnet-5-5", "low", False),
        ("anthropic", "claude-sonnet-5-5,EVIL=1", "low", False),
        ("anthropic", "$(touch /tmp/unsafe)", "low", False),
    ],
)
def test_validate_llm_config_checks_overrides_against_the_staging_routes(
    provider, model, effort, valid
):
    routes = CONFIG_ROOT / "staging" / "routes.yaml"
    if valid:
        validate_llm_config(routes, provider=provider, model=model, effort=effort)
    else:
        with pytest.raises(ConfigError):
            validate_llm_config(routes, provider=provider, model=model, effort=effort)


@pytest.mark.parametrize(
    "provider,model,effort,valid",
    [
        ("", "", "", True),
        ("", "", "max", False),
        ("", "", "low", True),
        ("openai", "gpt-6.1-sol", "medium", True),
        ("openai", "", "", False),
        ("openai", "gpt-6.1-sol", "none", False),
        ("openai", "gpt-6.1-sol\nEVIL=1", "medium", False),
    ],
)
def test_validate_llm_config_uses_the_given_environments_routes(provider, model, effort, valid):
    routes = CONFIG_ROOT / "prod" / "routes.yaml"
    if valid:
        validate_llm_config(routes, provider=provider, model=model, effort=effort)
    else:
        with pytest.raises(ConfigError):
            validate_llm_config(routes, provider=provider, model=model, effort=effort)
