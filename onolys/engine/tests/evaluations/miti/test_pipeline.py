"""The shipped MITI evaluation folder: its files exist, parse and fit together."""

import json
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from onolys_engine import Engine
from onolys_engine.implementation.core.protocol import load_protocol
from onolys_engine.implementation.steps.common.prompt import render
from onolys_engine.implementation.utils.constants import EVALUATIONS_DIR, SHARED_DIR

pytestmark = pytest.mark.unit

FOLDER = EVALUATIONS_DIR / "miti"
SHARED = SHARED_DIR


@pytest.fixture(scope="module")
def engine():
    return Engine.load("miti")


def test_the_evaluation_is_listed_and_its_protocol_loads(engine):
    assert "miti" in Engine.evaluations()
    assert engine.protocol().id == "miti" and engine.protocol().version == "4.2.1"


def test_expected_files_are_present():
    for rel in (
        "pipeline.yaml",
    ):
        assert (FOLDER / rel).is_file(), rel
    for rel in (
        "report.yaml", "prompts/code.md", "prompts/globals.md", "prompts/tips.md",
        "schemas/report.schema.json", "schemas/miti-result.schema.json",
    ):
        assert (SHARED / rel).is_file(), rel


def test_fewshot_files_are_synthetic_examples(engine):
    for name in ("code", "globals"):
        shots = json.loads(engine.protocol().data["fewshot"][f"fewshot/{name}.json"])
        assert isinstance(shots, list) and shots
        assert all(s.get("synthetic") is True for s in shots)


def test_the_protocol_contains_no_evaluation_settings(engine):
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
    from onolys_engine.implementation.steps.common import prompt

    code = render((SHARED / "prompts/code.md").read_text(), codes=prompt.codes_block(protocol),
                  fewshot_code="", output_format="", **prompt.instruction_variables(protocol))
    globals_ = render((SHARED / "prompts/globals.md").read_text(),
                      globals=prompt.globals_block(protocol), fewshot_globals="", output_format="",
                      **prompt.instruction_variables(protocol))
    tips = render((SHARED / "prompts/tips.md").read_text(), items=prompt.items_block(protocol),
                  fewshot_tips=protocol["fewshot"]["fewshot/tips.md"], output_format="",
                  **prompt.instruction_variables(protocol))
    assert "{{" not in code + globals_ + tips
    assert "## Codes" in code and "## Globals" in globals_ and "## Items" in tips


def test_globals_prompt_requires_behavior_evidence_for_low_scores():
    text = (SHARED / "prompts/globals.md").read_text() + load_protocol("miti-4.2.1").data["instructions"]["globals_rules"]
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
    assert schema == json.loads((SHARED / "schemas/report.schema.json").read_text())


def test_fixture_thresholds_have_every_limit():
    limits = yaml.safe_load((Path(__file__).resolve().parents[2] / "fixtures/miti/thresholds.yaml").read_text())
    assert {"count_mae_max", "globals_within_1_min", "bad_output_rate_max", "p95_latency_s_max",
            "tokens_per_run_max"} <= set(limits)
