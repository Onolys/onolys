"""The baseline copies MITI data by path and never imports the lean engine."""

import ast
import importlib.util
import json
import re
from pathlib import Path

import pytest
from onolys_engine.errors import InputError
from onolys_engine.protocol import load_protocol
from onolys_engine.transcript_v1 import TranscriptV1
from onolys_engine.validate import validate_output

from onolys_oneshot.config import load_config
from onolys_oneshot.render import render_prompt

ROOT = Path(__file__).resolve().parents[3]
ENGINE = ROOT / "engine/src/onolys_engine"


def test_all_pack_items_have_instruction_definitions():
    instructions = load_config("miti").instructions
    pack = load_protocol("miti-4.2.1").data
    # Both prompt sources must remain present; the copy is authored for one call.
    for name in ("code.md", "globals.md"):
        assert (ENGINE / "evaluations/miti/prompts" / name).read_text()
    for item in pack["items"]:
        assert re.search(rf"(?m)^### `{item['id']}` — {re.escape(item['label'])}$", instructions)
        assert " ".join(item["definition"].split()) in " ".join(instructions.split())


def test_generated_schema_matches_committed_scoring_subset():
    spec = importlib.util.spec_from_file_location("gen_miti_schema", ROOT / "scripts/gen_miti_schema.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    schema = load_config("miti").schema
    assert schema == module.generate_schema()
    assert set(schema["properties"]) == {"counts", "globals", "tips"}
    assert len(schema["properties"]["counts"]["properties"]) == 10
    assert len(schema["properties"]["globals"]["properties"]) == 4
    assert "title" not in schema["properties"]["tips"]["items"]["properties"]
    forbidden = {"quote", "instances", "offsets", "summaries", "scorecard", "run_info", "header"}
    assert not forbidden.intersection(re.findall(r'"(\w+)":', json.dumps(schema)))


def test_scoring_subset_requires_all_ids_and_enforces_ranges():
    schema = load_config("miti").schema
    output = {
        "counts": dict.fromkeys(schema["properties"]["counts"]["properties"], 0),
        "globals": dict.fromkeys(schema["properties"]["globals"]["properties"], 3),
        "tips": [],
    }
    assert validate_output(output, schema) == []
    output["counts"]["gi"] = -1
    assert validate_output(output, schema)
    output["counts"]["gi"] = 0
    output["globals"]["cct"] = 6
    assert validate_output(output, schema)
    del output["globals"]["cct"]
    assert validate_output(output, schema)


def test_model_params_exclude_known_engine_controls_but_reject_unknowns():
    config = load_config("miti")
    transcript = TranscriptV1(turns=[])
    controls = {"config": "miti", "preset": "claude", "speaker_map": {"A": "clinician"},
                "n_runs": 1, "seed": 42, "code_version": "test"}
    prompt = render_prompt(config, transcript, {**controls, "change_goal": "walk", "language": "en"})
    assert json.loads(prompt.user.split("Params:\n")[1]) == {"change_goal": "walk", "language": "en"}
    for params in ({}, {"change_goal": 1}, {"change_goal": "walk", "unexpected": True}):
        with pytest.raises(InputError):
            render_prompt(config, transcript, params)


def test_schema_generator_has_no_miti_code_imports():
    path = ROOT / "scripts/gen_miti_schema.py"
    for node in ast.walk(ast.parse(path.read_text())):
        modules = [alias.name for alias in node.names] if isinstance(node, ast.Import) else (
            [node.module or ""] if isinstance(node, ast.ImportFrom) else []
        )
        assert not any(name.startswith("onolys_miti") for name in modules)


def test_good_practice_is_existing_synthetic_fixture_with_explicit_roles():
    original = json.loads((ENGINE / "evaluations/miti/fixtures/good_practice.json").read_text())
    for turn in original["turns"]:
        turn["role"] = {"A": "clinician", "B": "client"}[turn["speaker"]]
    recorded_input = Path(__file__).parent / "fixtures/transcripts/good_practice.json"
    assert json.loads(recorded_input.read_text()) == original
