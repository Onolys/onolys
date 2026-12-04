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
        ("", "", "max", True),
        ("", "", "none", False),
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
    from onolys_engine import Model, Route, RouteRegistry
    from onolys_engine.support import (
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
    from onolys_engine import Transcript
    from onolys_engine.support import select_turns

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
    from onolys_engine import InvalidCodedSpan, Transcript
    from onolys_engine.support import select_turns

    with pytest.raises(InvalidCodedSpan):
        select_turns(Transcript.model_validate({"turns": [turn]}), span)


def test_root_surface_is_engine_types_and_errors_without_step_internals():
    import onolys_engine

    for name in (
        "Engine", "RunRequest", "EngineResult", "EngineError", "Transcript", "Instance",
        "make_client", "list_presets", "fixture_reply",
    ):
        assert name in onolys_engine.__all__
    for name in (
        "Volley", "ProtocolInfo", "StageStatus", "LLMClient", "SegmentParams", "RoleTurn",
        "build_volleys", "segment_params", "merge_codes", "select_turns", "evaluate",
        "label_for", "load_registry", "resolve_preset", "route_for_combo", "find_model",
        "load_models", "models_path",
    ):
        assert name not in onolys_engine.__all__
        assert not hasattr(onolys_engine, name)


def test_support_module_lists_the_helper_set_eval_uses():
    from onolys_engine import support

    assert set(support.__all__) == {
        "RoleTurn", "SegmentParams", "build_volleys", "evaluate", "find_model",
        "label_for", "load_models", "load_registry", "merge_codes", "models_path",
        "resolve_preset", "route_for_combo", "segment_params", "select_turns",
    }
    assert all(hasattr(support, name) for name in support.__all__)


def test_every_pipeline_uses_the_one_default_volley_policy():
    import yaml

    from onolys_engine.implementation.utils.constants import EVALUATIONS_DIR, PIPELINE_FILE
    from onolys_engine.support import SegmentParams, segment_params

    assert SegmentParams() == SegmentParams(3, 6, ["question"])
    for folder in sorted(p for p in EVALUATIONS_DIR.iterdir() if (p / PIPELINE_FILE).is_file()):
        raw = yaml.safe_load((folder / PIPELINE_FILE).read_text(encoding="utf-8"))
        calls = [e for e in raw["steps"] if e.get("use") == "segment.volleys"]
        assert all("with" not in c for c in calls), f"{folder.name} repeats the volley policy"
        if calls:
            assert segment_params(folder.name) == SegmentParams()


def test_build_volleys_over_hand_built_turns():
    from onolys_engine import TranscriptTurn
    from onolys_engine.support import RoleTurn, build_volleys, segment_params

    def turn(i, text):
        return TranscriptTurn(id=f"t{i}", speaker="s", text=text)

    turns = [
        RoleTurn(turn(1, "I drink most nights after work"), "subject"),
        RoleTurn(turn(2, "mm hm"), "other"),
        RoleTurn(turn(3, "and it helps me sleep"), "subject"),
        RoleTurn(turn(4, "What worries you about that? Tell me more please"), "other"),
        RoleTurn(turn(5, "I worry about my health"), "subject"),
    ]
    volleys = build_volleys(turns, segment_params("miti"))
    assert [[t.id for t in v.turns] for v in volleys] == [["t1", "t3"], ["t5"]]


def test_segment_params_finds_volleys_step_inside_repeat(tmp_path, monkeypatch):
    import yaml

    from onolys_engine.implementation.steps.segment import segment
    from onolys_engine.implementation.utils.constants import PIPELINE_FILE
    from onolys_engine.support import SegmentParams, segment_params

    folder = tmp_path / "nested"
    folder.mkdir()
    knobs = {"min_other_words": 2, "min_other_chars": 4, "break_on": []}
    steps = [{"repeat": 1, "steps": [{"use": "segment.volleys", "with": knobs}]}]
    (folder / PIPELINE_FILE).write_text(yaml.safe_dump({"steps": steps}), encoding="utf-8")
    monkeypatch.setattr(segment, "EVALUATIONS_DIR", tmp_path)
    assert segment_params("nested") == SegmentParams(2, 4, [])
