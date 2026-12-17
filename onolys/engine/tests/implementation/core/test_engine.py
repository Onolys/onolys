"""`Engine` on toy evaluation folders: loading, checks, running, output validation."""

import json

import pytest

from onolys_engine import Engine, OutputInvalid
from onolys_engine.implementation.core.engine import EngineResult, EngineRunInfo
from onolys_engine.implementation.core.request import CodedSpan, RunOptions, RunRequest
from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.transcript_v1 import Transcript
from onolys_engine.implementation.scoring.provenance import RunUsage
from onolys_engine.implementation.utils.errors import ConfigError, InputError, InvalidCodedSpan

TRANSCRIPT = Transcript.model_validate({"turns": [{"id": "t1", "speaker": "a", "text": "hi"}]})
SCHEMA = {"type": "object", "required": ["answer"], "properties": {"answer": {"type": "integer"}}}
seen_feedback: list = []


@step("toy.check_span")
def check_span(state):
    if state.request.coded_span is not None:
        raise InvalidCodedSpan("invalid_coded_span: toy")
    return state


@step("checks.toy_span", early=True)
def checks_toy_span(state):
    return check_span(state)


@step("toy.report", writes={"report"})
def report(state, answers):
    seen_feedback.append(state.ctx.feedback)
    state.report = {"answer": answers.pop(0)}
    return state


def evaluation(tmp_path, answers, retry=0):
    (tmp_path / "pipeline.yaml").write_text(
        f"output_retry: {retry}\n"
        "output_schema: schema.json\n"
        "steps:\n"
        "  - use: checks.toy_span\n"
        "  - use: toy.report\n"
        f"    with: {{answers: {json.dumps(answers)}}}\n",
        encoding="utf-8",
    )
    (tmp_path / "schema.json").write_text(json.dumps(SCHEMA), encoding="utf-8")
    return tmp_path


def test_unknown_evaluation_fails_at_load():
    with pytest.raises(InputError, match="unknown evaluation 'nope'"):
        Engine.load("nope")


def test_evaluations_lists_packaged_names():
    assert Engine.evaluations() == sorted(Engine.evaluations())


@pytest.mark.unit
@pytest.mark.parametrize(
    ("evaluation_name", "line_comparison"),
    [
        ("miti", "with_reasons"),
        ("miti-jev", "quote_only"),
        ("miti-parts", "quote_only"),
        ("oneshot-single", "with_reasons"),
        ("oneshot-split", "with_reasons"),
    ],
)
def test_shipped_line_comparison_modes(evaluation_name, line_comparison):
    assert Engine.load(evaluation_name).line_comparison == line_comparison


@pytest.mark.unit
@pytest.mark.parametrize("evaluation_name", ["miti", "miti-parts", "oneshot-single", "oneshot-split"])
def test_shipped_tips_pipelines_keep_seven_show_three(evaluation_name):
    assert Engine.load(evaluation_name).tips_show == 3


@pytest.mark.unit
def test_tips_show_is_none_without_a_tips_step(tmp_path):
    assert Engine.load(evaluation(tmp_path, [1])).tips_show is None


@pytest.mark.unit
def test_line_comparison_defaults_to_none(tmp_path):
    assert Engine.load(evaluation(tmp_path, [1])).line_comparison == "none"


@pytest.mark.unit
def test_unknown_line_comparison_mode_raises_config_error(tmp_path):
    folder = evaluation(tmp_path, [1])
    with (folder / "pipeline.yaml").open("a", encoding="utf-8") as pipeline:
        pipeline.write("line_comparison: invalid\n")
    with pytest.raises(ConfigError, match="pipeline line_comparison"):
        Engine.load(folder)


def test_protocol_missing_raises_config_error(tmp_path):
    engine = Engine.load(evaluation(tmp_path, [1]))
    with pytest.raises(ConfigError):
        engine.protocol()
    assert engine.output_schema() == SCHEMA


def test_check_input_runs_check_steps(tmp_path):
    engine = Engine.load(evaluation(tmp_path, [1]))
    engine.check_input(TRANSCRIPT, None)
    with pytest.raises(InvalidCodedSpan):
        engine.check_input(TRANSCRIPT, CodedSpan(start_turn=0, end_turn=1))


async def test_run_returns_report_as_output(tmp_path):
    engine = Engine.load(evaluation(tmp_path, [7]))
    result = await engine.run(RunRequest(transcript=TRANSCRIPT))
    assert result.output == {"answer": 7}


async def test_invalid_output_is_retried_once_with_feedback(tmp_path):
    seen_feedback.clear()
    engine = Engine.load(evaluation(tmp_path, ["bad", 3], retry=1))
    # the answers list lives in the parsed pipeline, so attempt 2 takes the next answer
    result = await engine.run(RunRequest(transcript=TRANSCRIPT))
    assert result.output == {"answer": 3}
    assert seen_feedback[0] is None and "did not match the schema" in seen_feedback[1]


async def test_invalid_output_without_retry_raises(tmp_path):
    engine = Engine.load(evaluation(tmp_path, ["bad"]))
    with pytest.raises(OutputInvalid) as info:
        await engine.run(RunRequest(transcript=TRANSCRIPT), RunOptions(request_id="r"))
    assert info.value.attempts == 1


def test_result_preserves_artifacts_and_engine_specific_run_info():
    artifacts = object()
    usage = RunUsage(input_tokens=4, output_tokens=5, calls=1, cache_read_tokens=2)
    info = EngineRunInfo(usage=usage, engine="stub", provenance={"version": "1"})
    result = EngineResult(output={"ok": True}, artifacts=artifacts, run_info=info)
    assert result.artifacts is artifacts
    assert result.run_info.model_dump()["provenance"] == {"version": "1"}
    assert result.run_info.usage.cost_usd is None
    assert result.run_info.usage.model_dump()["cache_read_tokens"] == 2
    assert EngineResult(output={}, run_info=info).artifacts is None
