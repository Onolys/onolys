"""Product detection uses the exact clinician model declared by its standalone pipeline."""

from time import monotonic

import pytest
from helpers.config import CONFIG_ROOT
from onolys_engine import ConfigError, TranscriptTurn

from onolys_api.pipeline.engine import (
    clinician_detection_engine,
    detect_clinician,
    detection_llm,
    miti_engine,
)
from onolys_api.pipeline.presets import PresetResolver
from onolys_api.utils.config import Settings

pytestmark = pytest.mark.unit

TURNS = [
    TranscriptTurn(id="t1", speaker="S1", text="What would you like to change?"),
    TranscriptTurn(id="t2", speaker="S2", text="I'd like to walk more."),
]


def settings_for(monkeypatch, env: str, *, key: str = "", adapters: str = "real") -> Settings:
    routes_file = str(CONFIG_ROOT / ("prod" if env == "prod" else "staging") / "routes.yaml")
    monkeypatch.setenv("ROUTES_FILE", routes_file)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-chat-key")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-chat-key")
    monkeypatch.setenv("TYPESAFE_API_KEY", key)
    return Settings(env=env, adapters=adapters, routes_file=routes_file)


def test_product_uses_separate_detection_and_scoring_pipelines():
    assert clinician_detection_engine().should_detect_clinician(None)
    assert miti_engine().clinician_detection_model is None


@pytest.mark.parametrize("env", ("local", "staging", "prod"))
async def test_product_uses_native_decisions_for_detection_when_key_is_wired(monkeypatch, env):
    settings = settings_for(monkeypatch, env, key="synthetic-worker-key")
    calls = []

    async def decide(**kwargs):
        calls.append(kwargs)
        return {
            "answers": {
                name: {
                    "type": "choice",
                    "choice": "client",
                    "probabilities": {"client": 0.95, "clinician": 0.05},
                }
                for name in kwargs["questions"]
            },
        }

    monkeypatch.setattr("litellm.adecisions", decide)
    llm = detection_llm(settings, None)
    speaker, record = await detect_clinician(TURNS, llm=llm, deadline=monotonic() + 10)

    (call,) = calls
    assert call["model"] == "typesafe/jev-1.14.0"
    assert call["api_key"] == "synthetic-worker-key"
    assert "S1" not in call["state"] and "S2" not in call["state"]
    assert speaker == record["speaker"] == "S2"
    assert record["model"] == call["model"]
    assert record["metrics"]["ok"] == 1

    scoring_preset = next(
        preset for preset in PresetResolver(settings).presets() if preset.name == "default"
    )
    assert scoring_preset.models == dict.fromkeys(("cheap", "mid", "strong"), "anthropic/claude-sonnet-5-5")


@pytest.mark.parametrize("env", ("staging", "prod"))
def test_detection_requires_the_declared_models_credential(monkeypatch, env):
    settings = settings_for(monkeypatch, env)
    PresetResolver(settings).check_keys()
    with pytest.raises(ConfigError, match="TYPESAFE_API_KEY"):
        detection_llm(settings, None)


def test_broken_scoring_preset_cannot_override_the_detector(monkeypatch):
    monkeypatch.setenv("DEFAULT_PRESET", "test-broken-llm")
    settings = settings_for(monkeypatch, "staging", key="synthetic-worker-key")
    (model,) = detection_llm(settings, None).routes
    assert model == clinician_detection_engine().clinician_detection_model
    scoring_preset = next(
        preset for preset in PresetResolver(settings).presets() if preset.name == "test-broken-llm"
    )
    assert all("does-not-exist" in value for value in scoring_preset.models.values())


async def test_stub_detection_stays_offline_without_a_credential(monkeypatch):
    settings = settings_for(monkeypatch, "staging", adapters="stub")
    speaker, record = await detect_clinician(TURNS, llm=detection_llm(settings, None))
    assert speaker in {"S1", "S2"}
    assert record["model"] == "fixture"
