"""The shipped MITI evaluation folder: its files exist, parse and fit together."""

import json

import pytest
import yaml
from jsonschema import Draft202012Validator

from onolys_engine import Engine
from onolys_engine.constants import EVALUATIONS_DIR
from onolys_engine.protocol import load_protocol
from onolys_engine.steps.prompt import render

pytestmark = pytest.mark.unit

FOLDER = EVALUATIONS_DIR / "miti"


@pytest.fixture(scope="module")
def engine():
    return Engine.load("miti")


def test_the_evaluation_is_listed_and_its_protocol_loads(engine):
    assert "miti" in Engine.evaluations()
    assert engine.protocol().id == "miti" and engine.protocol().version == "4.2.1"


def test_expected_files_are_present():
    for rel in (
        "pipeline.yaml", "report.yaml", "prompts/code.md", "prompts/globals.md", "prompts/tips.md",
        "schemas/report.schema.json",
        "schemas/miti-result.schema.json", "fixtures/expected.yaml", "fixtures/thresholds.yaml",
    ):
        assert (FOLDER / rel).is_file(), rel


def test_fewshot_files_are_synthetic_examples(engine):
    for name in ("code", "globals"):
        shots = json.loads(engine.protocol().data["fewshot"][f"fewshot/{name}.json"])
        assert isinstance(shots, list) and shots
        assert all(s.get("synthetic") is True for s in shots)


def test_pipeline_thresholds_live_in_the_pipeline_not_the_protocol(engine):
    calls = [(e.step.name, e.with_) for e in engine.pipeline.entries if hasattr(e, "step")]
    by_name = {}
    for name, with_ in calls:
        by_name.setdefault(name, []).append(with_)
    assert by_name["checks.duration_max"] == [{"minutes": 25, "severity": "error"}]
    assert by_name["checks.duration_min"] == [{"minutes": 10, "severity": "warn"}]
    assert by_name["checks.portion_words"] == [{"max": 6000}]
    assert by_name["checks.param_required"] == [{"name": "change_goal", "severity": "error"}]
    assert by_name["checks.min_turns"] == [
        {"role": "subject", "n": 5, "severity": "error"},
        {"role": "other", "n": 3, "severity": "error"},
    ]
    assert by_name["segment.volleys"] == [
        {"min_other_words": 3, "min_other_chars": 6, "break_on": ["question"]}
    ]
    assert not {"input_checks", "volley", "compare", "params"} & set(engine.protocol().data)


def test_pipeline_refers_only_to_files_that_exist(engine):
    raw = yaml.safe_load((FOLDER / "pipeline.yaml").read_text())

    def walk(entries):
        for e in entries:
            yield from e.get("parallel", [])
            if "use" in e:
                yield e
            if "steps" in e:
                yield from walk(e["steps"])

    for e in walk(raw["steps"]):
        for key in ("prompt", "fewshot", "report", "layout"):
            if key == "fewshot" and key in (e.get("with") or {}):
                assert e["with"][key] in engine.protocol().data["fewshot"]
            elif key in (e.get("with") or {}):
                assert (FOLDER / e["with"][key]).is_file(), e["with"][key]
    assert (FOLDER / raw["output_schema"]).is_file()


def test_prompts_render_with_their_placeholders_and_nothing_else():
    protocol = load_protocol("miti-4.2.1").data
    from onolys_engine.steps import prompt

    code = render((FOLDER / "prompts/code.md").read_text(), codes=prompt.codes_block(protocol),
                  fewshot_code="", output_format="", **prompt.instruction_variables(protocol, "coding"))
    globals_ = render((FOLDER / "prompts/globals.md").read_text(),
                      globals=prompt.globals_block(protocol), fewshot_globals="", output_format="",
                      **prompt.instruction_variables(protocol, "globals"))
    tips = render((FOLDER / "prompts/tips.md").read_text(), items=prompt.items_block(protocol),
                  fewshot_tips=protocol["fewshot"]["fewshot/tips.md"], output_format="",
                  **prompt.instruction_variables(protocol, "tips"))
    assert "{{" not in code + globals_ + tips
    assert "## Codes" in code and "## Globals" in globals_ and "## Items" in tips


def test_globals_prompt_requires_behavior_evidence_for_low_scores():
    text = (FOLDER / "prompts/globals.md").read_text() + load_protocol("miti-4.2.1").data["instructions"]["globals_rules"]
    assert "Low scores need evidence of clinician behavior that meets the low-score anchors." in text
    assert "Start from the default 3" in text
    assert "Rate four global dimensions" in text
    assert "a high score is allowed when no sustain talk occurs" in text
    assert "do not penalize the clinician when the client offers no change talk" in text


def test_tips_prompt_states_concrete_change_and_example_wording():
    text = load_protocol("miti-4.2.1").data["instructions"]["tips_rules"]
    for needle in ("one concrete change", "praise-only", "example wording", "ready to say"):
        assert needle in text


def test_the_output_schema_is_valid_and_matches_the_engines(engine):
    schema = engine.output_schema()
    Draft202012Validator.check_schema(schema)
    assert schema == json.loads((FOLDER / "schemas/report.schema.json").read_text())


def test_fixture_thresholds_have_every_limit():
    limits = yaml.safe_load((FOLDER / "fixtures/thresholds.yaml").read_text())
    assert {"count_mae_max", "globals_within_1_min", "bad_output_rate_max", "p95_latency_s_max",
            "tokens_per_run_max"} <= set(limits)
