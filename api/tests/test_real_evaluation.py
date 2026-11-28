"""The real Evaluation adapter runs the MITI engine once; no live calls."""

import re
import time
from pathlib import Path

import pytest
from onolys_engine import (
    Engine,
    EngineResult,
    InputError,
    LiteLLMClient,
    RunContext,
    RunInfo,
    Transcript,
)

from onolys_api.adapters import real
from onolys_api.adapters.base import EvaluationOutput
from onolys_api.adapters.real import RealEvaluation

pytestmark = pytest.mark.unit

PARAMS = {
    "change_goal": "cut back",
    "seed": "sess-1",
    "language": "en",
    "n_runs": 3,
    "preset": "default",
    "code_version": "abc123",
    "stub_title": "ignored",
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
            output={"schema_version": "1"}, artifacts={"code": {"x": 1}}, run_info=RunInfo(),
        )

    monkeypatch.setattr(Engine, "run", run)
    return rec


def make(llm=None) -> RealEvaluation:
    return RealEvaluation(llm_factory=lambda routes: llm or "llm")


def ctx() -> RunContext:
    return RunContext(llm=None, metrics=None, request_id="req-9", deadline=time.monotonic() + 900)


def transcript() -> Transcript:
    return Transcript(language="en", turns=[], duration_ms=0)


async def test_one_call_with_the_request_built_from_params(engine):
    cb = lambda stage, status: None  # noqa: E731
    out = await make().run(ctx(), transcript(), SPEAKERS, PARAMS, cb)
    assert len(engine.calls) == 1
    request, options = engine.calls[0]
    assert request.speaker_map == SPEAKERS
    assert (request.change_goal, request.seed, request.language, request.n_runs) == (
        "cut back", "sess-1", "en", 3
    )
    assert (request.preset, request.code_version, request.coded_span) == ("default", "abc123", None)
    assert options.progress is cb
    assert options.request_id == "req-9" and options.llm == "llm" and options.metrics is not None
    assert isinstance(out, EvaluationOutput)
    assert out.report == {"schema_version": "1"} and out.artifacts == {"code": {"x": 1}}


async def test_no_progress_cb_passes_none(engine):
    await make().run(ctx(), transcript(), SPEAKERS, PARAMS)
    assert engine.calls[0][1].progress is None


async def test_deadline_is_capped_at_eight_minutes(engine):
    before = time.monotonic()
    await make().run(ctx(), transcript(), SPEAKERS, PARAMS)
    deadline = engine.calls[0][1].deadline
    assert before + 470 < deadline <= time.monotonic() + 480


async def test_shorter_ctx_deadline_wins(engine):
    c = RunContext(llm=None, metrics=None, request_id="r", deadline=time.monotonic() + 60)
    await make().run(c, transcript(), SPEAKERS, PARAMS)
    assert engine.calls[0][1].deadline <= time.monotonic() + 60


async def test_unknown_preset_is_input_error_and_no_engine_call(engine):
    with pytest.raises(InputError):
        await RealEvaluation().run(
            ctx(), transcript(), SPEAKERS, {**PARAMS, "preset": "no-such-preset"}
        )
    assert engine.calls == []


async def test_default_llm_factory_builds_litellm_client_from_routes(engine):
    await RealEvaluation().run(ctx(), transcript(), SPEAKERS, PARAMS)
    assert isinstance(engine.calls[0][1].llm, LiteLLMClient)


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
    from onolys_api.transcription import SttRun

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
            output={"schema_version": "1"}, run_info=RunInfo(validation={"attempts": 1})
        )

    monkeypatch.setattr(Engine, "run", run)
    out = await make().run(ctx(), transcript(), SPEAKERS, PARAMS)
    assert out.run_info["validation"] == {"attempts": 1}
    assert "validation" not in out.report


async def test_failed_engine_keeps_completed_call_metrics_on_caller_context(monkeypatch):
    from onolys_engine import LLMRequest, Usage

    async def run(self, request, options=None):
        options.metrics.record(
            LLMRequest([], response_schema={}), "fixture",
            Usage(input_tokens=12, output_tokens=3, cost_usd=0.01), 5.0, 1, True,
        )
        raise InputError("failed after a completed call")

    monkeypatch.setattr(Engine, "run", run)
    caller = ctx()
    with pytest.raises(InputError):
        await make().run(caller, transcript(), SPEAKERS, PARAMS)
    assert caller.metrics.snapshot()["records"][0]["input_tokens"] == 12
