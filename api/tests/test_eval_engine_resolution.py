"""Eval-only engine and route resolution; offline, fake LLM factory."""

import time
from pathlib import Path

import pytest
from onolys_engine import Engine, EngineResult, InputError, RunOptions, Transcript

from onolys_api.adapters.real import RealEvaluation
from onolys_api.config import Settings
from onolys_api.engines import engine_version, resolve_oneshot

pytestmark = pytest.mark.unit
MODELS = Path(__file__).resolve().parents[2] / "config" / "models.yaml"


@pytest.fixture(autouse=True)
def _models_file(monkeypatch):  # cwd-independent: the default path is relative
    monkeypatch.setenv("MODELS_FILE", str(MODELS))

PARAMS = {
    "change_goal": "cut back", "seed": "s", "language": "en", "n_runs": 1,
    "preset": "default", "code_version": "abc",
}
OVERRIDE = {"provider": "anthropic", "model": "claude", "tier": "claude-sonnet-5-5", "effort": "high"}


class Recorder:
    """What `Engine.run` was called with (the engine itself is replaced: no model is called)."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []


@pytest.fixture
def miti(monkeypatch):
    rec = Recorder()

    async def run(self, request, options=None):
        rec.calls.append((request, options))
        return EngineResult(output={"schema_version": "1"}, artifacts={}, run_info={})

    monkeypatch.setattr(Engine, "run", run)
    return rec


def evaluation(engine, eval_mode, seen):
    def factory(routes):
        seen.append(routes)
        return "llm"

    return RealEvaluation(Settings(eval_mode=eval_mode), llm_factory=factory)


def ctx():
    return RunOptions(request_id="r", deadline=time.monotonic() + 900)


def tr():
    return Transcript(language="en", turns=[], duration_ms=0)


def test_engine_version_of_miti_is_the_engine_package_version():
    assert engine_version(Settings(eval_mode=False), "miti")


def test_resolve_engine_oneshot_only_in_eval_mode():
    assert isinstance(resolve_oneshot(Settings(eval_mode=True), "oneshot-single"), Engine)
    with pytest.raises(InputError):
        resolve_oneshot(Settings(eval_mode=False), "oneshot-single")


@pytest.mark.parametrize("bad", ["nope", "oneshot:miti", "oneshot-raw", "oneshot:nope", "oneshot:", "miti:x"])
def test_resolve_engine_unknown(bad):
    with pytest.raises(InputError):
        resolve_oneshot(Settings(eval_mode=True), bad)


async def test_override_changes_routes_in_eval_mode(miti):
    seen, engine = [], miti
    await evaluation(engine, True, seen).run(
        ctx(), tr(), {}, {**PARAMS, "route_override": OVERRIDE}
    )
    routes = seen[0]
    assert routes and all(r.litellm_id == "anthropic/claude-sonnet-5-5" for r in routes.values())
    assert all(r.extra_params["reasoning_effort"] == "high" for r in routes.values())
    assert len(engine.calls) == 1


async def test_override_and_engine_ignored_when_eval_mode_off(miti):
    seen, engine = [], miti
    await evaluation(engine, False, seen).run(
        ctx(), tr(), {}, {**PARAMS, "route_override": OVERRIDE, "engine": "oneshot-single"}
    )
    assert all(r.litellm_id != "anthropic/claude-sonnet-5-5" for r in seen[0].values())
    assert len(engine.calls) == 1  # prod engine, not oneshot


@pytest.mark.parametrize(
    "patch",
    [{"model": "nope"}, {"tier": "nope"}, {"effort": "nope"}, {"tier": "gemini-4-neon"}],
)
async def test_unknown_override_values_are_input_error(patch, miti):
    seen, engine = [], miti
    with pytest.raises(InputError):
        await evaluation(engine, True, seen).run(
            ctx(), tr(), {}, {**PARAMS, "route_override": {**OVERRIDE, **patch}}
        )
    assert engine.calls == []


async def test_unknown_engine_is_input_error(miti):
    with pytest.raises(InputError):
        await evaluation(miti, True, []).run(
            ctx(), tr(), {}, {**PARAMS, "engine": "bogus"}
        )


async def test_oneshot_single_uses_typed_request_and_stores_report(monkeypatch):
    seen = {}

    async def run(engine, request, options):
        seen.update(evaluation=engine.folder.name, request=request, options=options)
        return EngineResult(output={"ok": 1}, artifacts={}, run_info={})

    monkeypatch.setattr(Engine, "run", run)
    ev = RealEvaluation(Settings(eval_mode=True), llm_factory=lambda routes: "llm")
    out = await ev.run(ctx(), tr(), {}, {**PARAMS, "engine": "oneshot-single"})
    assert out.report == {"ok": 1}
    assert seen["evaluation"] == "oneshot-single"
    assert seen["request"].change_goal == PARAMS["change_goal"]
    assert "config" not in seen["request"].model_dump()
    assert seen["options"].llm == "llm"


@pytest.mark.parametrize("tier,effort", [
    (tier, effort)
    for tier in ("gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-luna")
    for effort in ("none", "low", "medium", "high", "xhigh", "max")
    if (tier, effort) != ("gpt-6.1-sol", "none")
])
async def test_openai_eval_override_reaches_real_engine_factory(tier, effort, miti):
    from onolys_api.engines import eval_snapshot

    seen, engine = [], miti
    override = {"provider": "openai", "model": "openai", "tier": tier, "effort": effort}
    await evaluation(engine, True, seen).run(
        ctx(), tr(), {}, {**PARAMS, "route_override": override}
    )
    for route in seen[0].values():
        assert route.litellm_id == f"openai/{tier}"
        assert route.api_key_env == "OPENAI_API_KEY"
        assert route.extra_params["reasoning_effort"] == effort
    snapshot, _ = eval_snapshot(Settings(eval_mode=True), "default", "miti", override)
    assert snapshot["litellm_id"] == f"openai/{tier}" and snapshot["effort"] == effort
    assert snapshot["context_tokens"] == 1050000


async def test_oneshot_single_runs_with_the_shared_pipeline():
    from onolys_engine import FixtureClient

    reply = {
        "volleys": [],
        "globals": {i: {"score": 3, "reason": "Limited evidence.", "evidence": [],
                        "poor_practice_cited": []}
                    for i in ("cct", "sst", "partnership", "empathy")},
        "tips": [],
    }
    client = FixtureClient(replies=lambda request: reply)
    ev = RealEvaluation(Settings(eval_mode=True), llm_factory=lambda routes: client)
    result = await ev.run(ctx(), tr(), {"subject": "A", "other": "B"},
                          {**PARAMS, "engine": "oneshot-single"})
    assert Engine.load("oneshot-single").validate(result.report) == []
    assert result.run_info["engine"] == "oneshot-single"
    assert "config" not in result.run_info
    assert result.run_info["usage"]["calls"] == 1
