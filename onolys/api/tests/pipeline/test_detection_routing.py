"""Product clinician detection uses the live worker's dedicated model route."""

from time import monotonic

import pytest
from helpers.config import CONFIG_ROOT
from onolys_engine import TranscriptTurn

from onolys_api.pipeline.engine import detect_clinician, detection_llm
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


@pytest.mark.parametrize("env", ("staging", "prod"))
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
    llm, model_kind = detection_llm(settings, "default", None)
    speaker, record = await detect_clinician(
        TURNS, llm=llm, model_kind=model_kind, deadline=monotonic() + 10,
    )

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


@pytest.mark.parametrize(
    ("env", "key", "preset", "model"),
    [
        ("staging", "", "default", "anthropic/claude-sonnet-5-5"),
        ("prod", "", "default", "anthropic/claude-sonnet-5-5"),
        ("staging", "synthetic-worker-key", "test-broken-llm", "gemini/gemini-does-not-exist-0"),
        ("staging", "synthetic-worker-key", "test-broken-tiers", "gemini/gemini-does-not-exist-0"),
        ("local", "synthetic-worker-key", "default", "anthropic/claude-sonnet-5-5"),
    ],
)
def test_chat_route_is_preserved_for_unwired_workers_test_presets_and_local(
    monkeypatch, env, key, preset, model,
):
    settings = settings_for(monkeypatch, env, key=key)
    PresetResolver(settings).check_keys()
    llm, model_kind = detection_llm(settings, preset, None)
    assert model_kind == "chat"
    assert llm.routes["cheap"].litellm_id == model


async def test_stub_detection_stays_offline_even_with_a_key(monkeypatch):
    settings = settings_for(monkeypatch, "staging", key="synthetic-worker-key", adapters="stub")
    llm, model_kind = detection_llm(settings, None, None)
    speaker, record = await detect_clinician(TURNS, llm=llm, model_kind=model_kind)
    assert speaker in {"S1", "S2"}
    assert record["model"] == "fixture"
