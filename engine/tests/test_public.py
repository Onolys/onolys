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


def test_public_catalog_loaders_and_summary_arithmetic():
    from onolys_engine import (
        Model,
        Route,
        RouteRegistry,
        evaluate,
        find_model,
        label_for,
        load_models,
        load_registry,
        models_path,
        resolve_preset,
    )

    routes_file = CONFIG_ROOT / "staging" / "routes.yaml"
    registry = load_registry(routes_file, env={})
    assert isinstance(registry, RouteRegistry)
    routes, _ = resolve_preset("default", registry, env={})
    assert all(isinstance(route, Route) for route in routes.values())
    catalog = load_models(models_path({}, routes_file))
    model = next(iter(catalog.values()))
    assert isinstance(model, Model)
    tier = next(iter(model.tiers))
    assert find_model(catalog, model.provider, tier) is model
    assert evaluate("complex / (simple + complex)", {"simple": 2, "complex": 3}) == 0.6
    assert evaluate("complex / simple", {"simple": 0, "complex": 3}) is None
    assert label_for(3.96, {"fair": 3, "good": 4}, ndigits=1) == "good"


@pytest.mark.parametrize("span,ids", [
    (None, ["a", "b", "c", "d"]),
    ({"start_turn": 1, "end_turn": 3}, ["b", "c"]),
    ({"start_ms": 1000, "end_ms": 2000}, ["b", "d"]),
    ({"start_ms": 1999, "end_ms": 3000}, ["b", "c", "d"]),
])
def test_public_turn_selector_keeps_half_open_boundaries_and_untimed_turns(span, ids):
    from onolys_engine import Transcript, select_turns

    transcript = Transcript.model_validate({"turns": [
        {"id": "a", "speaker": "T", "text": "first", "start_ms": 0, "end_ms": 1000},
        {"id": "b", "speaker": "C", "text": "second", "start_ms": 1000, "end_ms": 2000},
        {"id": "c", "speaker": "T", "text": "third", "start_ms": 2500},
        {"id": "d", "speaker": "C", "text": "untimed"},
    ]})
    original = transcript.model_dump()
    selected = select_turns(transcript, span)
    assert [turn.id for turn in selected] == ids
    assert transcript.model_dump() == original
    assert all(turn is transcript.turns[[t.id for t in transcript.turns].index(turn.id)] for turn in selected)


@pytest.mark.parametrize("turn,span", [
    ({"id": "a", "speaker": "T", "text": "first"}, {"start_ms": 0, "end_ms": 1000}),
    ({"id": "a", "speaker": "T", "text": "first", "start_ms": 0, "end_ms": 1000},
     {"start_ms": 2000, "end_ms": 3000}),
    ({"id": "a", "speaker": "T", "text": "first"}, {"start_turn": 0, "end_turn": 2}),
])
def test_public_turn_selector_rejects_invalid_or_empty_time_selection(turn, span):
    from onolys_engine import InvalidCodedSpan, Transcript, select_turns

    with pytest.raises(InvalidCodedSpan):
        select_turns(Transcript.model_validate({"turns": [turn]}), span)
