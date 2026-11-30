"""Part-coder examples are generated from the protocol's quoted examples."""

import json
from shutil import copytree

import pytest
import yaml

from onolys_engine import engine as engine_module
from onolys_engine.constants import EVALUATIONS_DIR, PROTOCOLS_DIR
from onolys_engine.engine import Engine
from onolys_engine.errors import ConfigError
from onolys_engine.loader import load_pipeline
from onolys_engine.protocol import load_protocol
from onolys_engine.request import RunOptions, RunRequest
from onolys_engine.steps import llm_code
from onolys_engine.transcript_v1 import Transcript

pytestmark = pytest.mark.unit

PROTOCOL = "miti-4.2.1"
FEWSHOT = "fewshot/code.json"
ADDON = "Return one code per active part ID."


@pytest.fixture
def part_evaluation(tmp_path, monkeypatch):
    combos = tmp_path / "combos"
    combos.mkdir()
    (combos / "combos.yaml").write_text(
        "- {segment: parts, coder: llm.code_batches, addon: part.md, model_kind: chat}\n",
        encoding="utf-8",
    )
    (combos / "part.md").write_text(ADDON, encoding="utf-8")
    folder = tmp_path / "parts"
    folder.mkdir()
    (folder / "pipeline.yaml").write_text(yaml.safe_dump({
        "protocol": PROTOCOL,
        "steps": [
            {"use": "segment.volleys",
             "with": {"min_other_words": 3, "min_other_chars": 6, "break_on": ["question"]}},
            {"use": "segment.parts"},
            {"repeat": 1, "steps": [{"parallel": [{"use": "llm.code_batches", "with": {
                "prompt": str(EVALUATIONS_DIR / "miti" / "prompts" / "code.md"),
                "fewshot": FEWSHOT,
                "batch": {"parts": 1},
                "context_turns": 6,
                "addon": "part.md",
            }}]}]},
        ],
    }), encoding="utf-8")
    monkeypatch.setattr(engine_module, "load_pipeline", lambda path: load_pipeline(path, combos))
    return folder


def test_loaded_examples_use_transcript_part_ids_and_come_after_addon(part_evaluation):
    engine = Engine.load(part_evaluation)
    state = engine._state(RunRequest(transcript=Transcript(turns=[])), RunOptions(), None)
    source = engine.protocol().data["fewshot"][FEWSHOT]
    assert source == (PROTOCOLS_DIR / PROTOCOL / FEWSHOT).read_text(encoding="utf-8")

    # The run uses the preconverted examples even if the raw source is unavailable.
    del engine.protocol().data["fewshot"][FEWSHOT]
    prompt = str(EVALUATIONS_DIR / "miti" / "prompts" / "code.md")
    prefix = llm_code._prompt_prefix(state, prompt, FEWSHOT, schema="PART RESPONSE SCHEMA")
    framing, examples = prefix.split("## Examples\n")
    assert framing.startswith("<!-- DRAFT") and framing.rstrip().endswith(ADDON)
    assert "PART RESPONSE SCHEMA" in framing
    expected_outputs = [
        [{"id": "p2.1", "code": "cr"}, {"id": "p2.2", "code": "question"}],
        [{"id": "p2.1", "code": None}, {"id": "p2.2", "code": "seek_collab"},
         {"id": "p2.3", "code": "emphasize_autonomy"}],
    ]
    for example, original, expected in zip(
        examples.strip().split("\n\n"), json.loads(source), expected_outputs, strict=True,
    ):
        _, body = example.split("\nInput:\n")
        in_json, out_json = body.split("\nOutput:\n")
        actual_input = json.loads(in_json)
        assert actual_input["context"] == original["input"]["context"]
        (clinician,) = actual_input["turns"]
        assert clinician["speaker"] == "clinician" and set(clinician) == {"speaker", "parts"}
        assert " ".join(part["text"] for part in clinician["parts"]) == (
            original["input"]["turns"][0]["text"]
        )
        assert [part["id"] for part in clinician["parts"]] == [item["id"] for item in expected]
        assert json.loads(out_json) == {"parts": expected}
    assert not (PROTOCOLS_DIR / PROTOCOL / "fewshot" / "code-parts.json").exists()


@pytest.mark.parametrize(
    ("text", "quote", "error"),
    [
        ("Okay. Okay.", "Okay.", "ambiguous"),
        ("That sounds okay. okay.", "okay.", "ambiguous"),
        ("Okay. Next.", "Okay. Next.", "does not match"),
        ("That works fine.", "works fine.", "does not match"),
    ],
)
def test_invalid_quoted_examples_fail_at_engine_load(
    part_evaluation, monkeypatch, tmp_path, text, quote, error,
):
    protocols = tmp_path / "protocols"
    copytree(PROTOCOLS_DIR / PROTOCOL, protocols / PROTOCOL)
    path = protocols / PROTOCOL / FEWSHOT
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw[0]["input"]["turns"][0]["text"] = text
    raw[0]["output"]["volleys"][0]["utterances"] = [
        {"quote": quote, "code": "cr", "rationale": "Synthetic."},
    ]
    path.write_text(json.dumps(raw), encoding="utf-8")
    monkeypatch.setattr(engine_module, "load_protocol", lambda name: load_protocol(name, protocols))
    with pytest.raises(ConfigError, match=rf"fewshot/code.json example 1.*{error}"):
        Engine.load(part_evaluation)


def test_examples_match_within_their_volley_and_fill_unmentioned_parts(
    part_evaluation, monkeypatch, tmp_path,
):
    protocols = tmp_path / "protocols"
    copytree(PROTOCOLS_DIR / PROTOCOL, protocols / PROTOCOL)
    path = protocols / PROTOCOL / FEWSHOT
    example = {
        "input": {
            "context": [{"speaker": "client", "text": "Earlier."}],
            "turns": [
                {"speaker": "clinician", "text": "Okay. Next.", "volley_id": "v1"},
                {"speaker": "client", "text": "In between."},
                {"speaker": "clinician", "text": "Okay.", "volley_id": "v2"},
            ],
        },
        "output": {"volleys": [
            {"volley_id": "v2", "utterances": [
                {"quote": "okay.", "code": "cr", "rationale": "Synthetic."},
            ]},
            {"volley_id": "v1", "utterances": [
                {"quote": "Okay.", "code": "sr", "rationale": "Synthetic."},
            ]},
        ]},
    }
    path.write_text(json.dumps([example]), encoding="utf-8")
    monkeypatch.setattr(engine_module, "load_protocol", lambda name: load_protocol(name, protocols))
    engine = Engine.load(part_evaluation)
    state = engine._state(RunRequest(transcript=Transcript(turns=[])), RunOptions(), None)
    prompt = str(EVALUATIONS_DIR / "miti" / "prompts" / "code.md")
    prefix = llm_code._prompt_prefix(state, prompt, FEWSHOT, schema="PART RESPONSE SCHEMA")
    _, body = prefix.split("\nInput:\n")
    in_json, out_json = body.split("\nOutput:\n")
    assert json.loads(in_json)["turns"] == [
        {"speaker": "clinician", "parts": [
            {"id": "p2.1", "text": "Okay."}, {"id": "p2.2", "text": "Next."},
        ]},
        {"speaker": "client", "text": "In between."},
        {"speaker": "clinician", "parts": [{"id": "p4.1", "text": "Okay."}]},
    ]
    assert json.loads(out_json) == {"parts": [
        {"id": "p2.1", "code": "sr"}, {"id": "p2.2", "code": None}, {"id": "p4.1", "code": "cr"},
    ]}
