"""The real Evaluation adapter runs the MITI engine once; no live calls."""

import os
import re
import time
from pathlib import Path

import pytest
import yaml
from onolys_engine import (
    Engine,
    EngineResult,
    InputError,
    RunOptions,
    Transcript,
    fixture_client,
)

from onolys_api.pipeline import engine as real
from onolys_api.pipeline.engine import EvaluationOutput, RealEvaluation
from onolys_api.utils.constants import MITI_EVALUATION

pytestmark = pytest.mark.unit

PARAMS = {
    "change_goal": "cut back",
    "language": "en",
    "n_runs": 3,
    "preset": "default",
    "code_version": "abc123",
}
SPEAKERS = {"subject": "A"}


class Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple] = []  # (request, options)


@pytest.fixture
def engine(monkeypatch):
    rec = Recorder()

    async def run(self, request, options=None):
        rec.calls.append((request, options))
        return EngineResult(
            output={"schema_version": "1"}, artifacts={"code": {"x": 1}},
            run_info={"engine": "miti", "usage": {}},
        )

    monkeypatch.setattr(Engine, "run", run)
    return rec


def make(llm=None) -> RealEvaluation:
    return RealEvaluation(llm_factory=lambda preset: llm or "llm")


def ctx() -> RunOptions:
    return RunOptions(request_id="req-9", deadline=time.monotonic() + 900)


def transcript() -> Transcript:
    return Transcript(language="en", turns=[], duration_ms=0)


async def test_one_call_with_the_request_built_from_params(engine):
    cb = lambda stage, status: None  # noqa: E731
    out = await make().run(ctx(), transcript(), SPEAKERS, PARAMS, cb)
    assert len(engine.calls) == 1
    request, options = engine.calls[0]
    assert request.speaker_map == SPEAKERS
    assert (request.change_goal, request.language, request.n_runs) == (
        "cut back", "en", 3
    )
    assert (request.preset, request.code_version, request.coded_span) == ("default", "abc123", None)
    assert options.progress is cb
    assert options.request_id == "req-9" and options.llm == "llm" and options.metrics is not None
    assert isinstance(out, EvaluationOutput)
    assert out.report == {"schema_version": "1"} and out.artifacts == {"code": {"x": 1}}


async def test_no_progress_cb_passes_none(engine):
    await make().run(ctx(), transcript(), SPEAKERS, PARAMS)
    assert engine.calls[0][1].progress is None


@pytest.mark.parametrize("invalid", [{}, {"n_runs": 0}, {"n_runs": None}])
async def test_invalid_run_count_fails_before_engine_call(engine, invalid):
    params = {key: value for key, value in PARAMS.items() if key != "n_runs"} | invalid
    with pytest.raises(ValueError, match="n_runs"):
        await make().run(ctx(), transcript(), SPEAKERS, params)
    assert engine.calls == []


async def test_deadline_is_capped_at_eight_minutes(engine):
    before = time.monotonic()
    await make().run(ctx(), transcript(), SPEAKERS, PARAMS)
    deadline = engine.calls[0][1].deadline
    assert before + 470 < deadline <= time.monotonic() + 480


async def test_shorter_ctx_deadline_wins(engine):
    c = RunOptions(request_id="r", deadline=time.monotonic() + 60)
    await make().run(c, transcript(), SPEAKERS, PARAMS)
    assert engine.calls[0][1].deadline <= time.monotonic() + 60


async def test_unknown_preset_is_input_error_and_no_engine_call(engine):
    with pytest.raises(InputError):
        await RealEvaluation().run(
            ctx(), transcript(), SPEAKERS, {**PARAMS, "preset": "no-such-preset"}
        )
    assert engine.calls == []


async def test_default_llm_factory_builds_a_client_from_preset(engine, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    await RealEvaluation().run(ctx(), transcript(), SPEAKERS, PARAMS)
    assert hasattr(engine.calls[0][1].llm, "send")


def test_adapter_names_no_model_or_provider():
    src = Path(real.__file__).read_text().lower()
    code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("#"))
    # strip the STT section's registry keys (provider keys are data); check Evaluation part
    part = code[code.index("class realevaluation") :]
    assert not re.search(
        r"claude|anthropic|gemini|gpt|openai|vertex|sonnet|haiku|opus|litellm_id", part
    )


@pytest.mark.parametrize(
    "coded_span",
    [{"start_ms": 0, "end_ms": 600_000}, {"start_turn": 0, "end_turn": 2}],
    ids=["milliseconds", "turns"],
)
async def test_a_caller_coded_span_reaches_the_engine_unchanged(engine, coded_span):
    await make().run(ctx(), transcript(), SPEAKERS, {**PARAMS, "coded_span": coded_span})
    assert engine.calls[0][0].coded_span.model_dump() == coded_span


async def test_session_stt_provenance_passes_outside_transcript(engine):
    from onolys_engine import SttRun

    run = SttRun(provider="fixture", model="fixture", language_requested="en",
                 adapter_version="fixture-1").model_dump()
    await make().run(ctx(), transcript(), SPEAKERS, {**PARAMS, "stt_run": run})
    request = engine.calls[0][0]
    assert request.stt_run.model_dump() == run
    assert "stt_run" not in request.transcript.model_dump()


async def test_engine_failure_propagates_unchanged_without_wrapper_retry(monkeypatch):
    from onolys_engine import LLMBadOutput

    failure = LLMBadOutput("PHI-provider-output")
    calls = []

    async def run(self, request, options=None):
        calls.append(1)
        raise failure

    monkeypatch.setattr(Engine, "run", run)
    with pytest.raises(LLMBadOutput) as caught:
        await make().run(ctx(), transcript(), SPEAKERS, PARAMS)
    assert caught.value is failure and len(calls) == 1


async def test_validation_metadata_is_preserved_outside_report(monkeypatch):
    async def run(self, request, options=None):
        return EngineResult(
            output={"schema_version": "1"},
            run_info={"engine": "miti", "usage": {}, "validation": {"attempts": 1}},
        )

    monkeypatch.setattr(Engine, "run", run)
    out = await make().run(ctx(), transcript(), SPEAKERS, PARAMS)
    assert out.run_info["validation"] == {"attempts": 1}
    assert "validation" not in out.report


async def test_failed_engine_keeps_completed_call_metrics_on_caller_context(monkeypatch):
    from helpers.engine_fixtures import call_record

    async def run(self, request, options=None):
        options.metrics.records.append(call_record(input_tokens=12, output_tokens=3, cost_usd=0.01))
        raise InputError("failed after a completed call")

    monkeypatch.setattr(Engine, "run", run)
    caller = ctx()
    with pytest.raises(InputError):
        await make().run(caller, transcript(), SPEAKERS, PARAMS)
    assert caller.metrics.snapshot()["records"][0]["input_tokens"] == 12


async def test_injected_client_factory_receives_the_chosen_preset(engine):
    seen = []
    client = object()

    def factory(preset):
        seen.append(preset)
        return client

    await RealEvaluation(llm_factory=factory).run(ctx(), transcript(), SPEAKERS, PARAMS)
    assert seen == ["default"]
    assert engine.calls[0][1].llm is client


async def test_default_factory_honors_chosen_preset(engine, monkeypatch, tmp_path):
    source = Path(os.environ["ROUTES_FILE"])
    data = yaml.safe_load(source.read_text())
    data["extends"] = str((source.parent / data["extends"]).resolve())
    data["presets"]["selected"] = {"routes": {"mid": {"litellm_id": "example/chosen"}}}
    routes = tmp_path / "routes.yaml"
    routes.write_text(yaml.safe_dump(data))
    monkeypatch.setenv("ROUTES_FILE", str(routes))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    await RealEvaluation().run(ctx(), transcript(), SPEAKERS, {**PARAMS, "preset": "selected"})
    assert engine.calls[0][1].llm.routes["mid"].litellm_id == "example/chosen"


@pytest.mark.parametrize("adapters", ["stub", "real"])
async def test_modes_share_typed_engine_request_and_run_options(engine, adapters, monkeypatch):
    from onolys_api.pipeline.engine import RealEvaluation as PipelineEvaluation
    from onolys_api.utils.config import Settings

    if adapters == "real":
        monkeypatch.setattr(
            real, "_llm_from_preset", lambda preset: fixture_client(MITI_EVALUATION)
        )
    caller = ctx()
    callback = lambda stage, status: None  # noqa: E731
    span = {"start_turn": 0, "end_turn": 2}
    await PipelineEvaluation(Settings(adapters=adapters)).run(
        caller, transcript(), SPEAKERS, {**PARAMS, "coded_span": span}, callback
    )
    assert len(engine.calls) == 1
    request, options = engine.calls[0]
    assert request.speaker_map == SPEAKERS
    assert request.coded_span.model_dump() == span
    assert request.change_goal == PARAMS["change_goal"]
    assert request.n_runs == PARAMS["n_runs"]
    assert options.progress is callback and options.metrics is caller.metrics
    assert options.request_id == caller.request_id
    assert options.deadline <= caller.deadline
    assert hasattr(options.llm, "send")
