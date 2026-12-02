"""report.schema.json : fixtures validate, malformed docs are rejected, the schema is
generated from the models and in sync, quotes in fixtures are real transcript substrings."""

import copy
import json

import pytest
from helpers.report_fixtures import REPORT_SCHEMA as SCHEMA_PATH
from helpers.report_fixtures import load
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from onolys_engine.implementation.core.transcript_v1 import Transcript
from onolys_engine.implementation.report.model import Report, report_schema, schema_text
from onolys_engine.implementation.scoring.result import MitiResult
from onolys_engine.implementation.utils.constants import SCHEMA_VERSION
from onolys_engine.implementation.utils.validate import validate_output

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def report_doc():
    return load("report_no_rating.json")


@pytest.fixture(scope="module")
def transcript():
    return load("transcript.json")


@pytest.fixture(scope="module")
def validator():
    schema = json.loads(SCHEMA_PATH.read_text())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def test_fixture_report_validates_in_schema_and_models(validator, report_doc):
    assert list(validator.iter_errors(report_doc)) == []
    assert validate_output(report_doc, validator.schema) == []
    model = Report.model_validate(report_doc)
    assert json.loads(model.model_dump_json(exclude_none=False)) is not None


def _rm(path):
    def f(d):
        node = d
        for p in path[:-1]:
            node = node[p]
        del node[path[-1]]

    return f


MUTATIONS = {
    "missing_header": _rm(["header"]),
    "missing_scorecard": _rm(["scorecard"]),
    "missing_tips": _rm(["tips"]),
    "missing_method": _rm(["method"]),
    "missing_run_info": _rm(["run_info"]),
    "bad_version": lambda d: d.update(schema_version="9.9.9"),
    "extra_top_key": lambda d: d.update(surprise=1),
    "bad_kind": lambda d: d["scorecard"][0].update(kind="other"),
    "method_extra_key": lambda d: d["method"].update(extra="x"),
    "negative_offset": lambda d: d["tips"][0]["quote"].update(start=-1),
    "bad_rank": lambda d: d["tips"][0].update(rank=0),
    "bad_warning_code": lambda d: d["warnings"].append({"code": "Not A Code"}),
    "n_runs_zero": lambda d: d["header"].update(n_runs=0),
    "string_count": lambda d: d["behaviours"][0].update(instances_total="many"),
}


@pytest.mark.parametrize("name", sorted(MUTATIONS))
def test_malformed_rejected_by_schema_and_models(validator, name):
    doc = copy.deepcopy(load("report_no_rating.json"))
    MUTATIONS[name](doc)
    assert list(validator.iter_errors(doc)), "schema accepted a malformed report"
    assert validate_output(doc, validator.schema)
    with pytest.raises(ValidationError):
        Report.model_validate(doc)


@pytest.mark.parametrize("value", [None, {
    "parts": [{
        "id": "p1.1", "turn_id": "t1", "start": 0, "end": 2,
        "label": "none", "probabilities": {"none": 0.8, "sr": 0.2},
    }],
    "globals": {"empathy": {"label": "3", "probabilities": {"3": 1.0}}},
}])
def test_classifier_accepts_null_or_decisions(validator, report_doc, value):
    doc = {**report_doc, "classifier": value}
    validator.validate(doc)
    assert Report.model_validate(doc).model_dump(mode="json")["classifier"] == value


def test_report_without_classifier_validates(validator, report_doc):
    doc = {key: value for key, value in report_doc.items() if key != "classifier"}
    validator.validate(doc)
    assert Report.model_validate(doc).classifier is None


def test_committed_schema_in_sync_with_models():
    """Regenerate with `tools/write_schemas.py --write`."""
    assert SCHEMA_PATH.read_text() == schema_text()
    assert json.loads(SCHEMA_PATH.read_text()) == report_schema()


def test_schema_version_pinned():
    schema = json.loads(SCHEMA_PATH.read_text())
    assert SCHEMA_VERSION == "0.0.1"
    assert schema["properties"]["schema_version"]["const"] == "0.0.1"


def test_types_load_from_schema_keys():
    """The typed Report has exactly the top-level keys that the schema lists."""
    schema = json.loads(SCHEMA_PATH.read_text())
    keys = set(schema["properties"])
    assert keys == set(Report.model_fields)
    assert keys == {
        "schema_version", "request_id", "created_at", "header", "layout", "scorecard", "globals",
        "behaviours", "summaries", "tips", "method", "warnings",
        "run_info", "classifier",
    }
    assert set(schema["required"]) == keys - {"request_id", "classifier"}
    assert set(schema["$defs"]["Header"]["properties"]) == {
        "change_goal", "protocol", "language", "coded_span", "subject_speaker", "n_runs",
        "models", "stt", "preset", "code_version", "params",
    }


def test_fixture_transcript_and_result_are_valid():
    t = load("transcript.json")
    Transcript.model_validate(t)
    MitiResult.model_validate(load("miti_result.json"))
    sm = load("speaker_map.json")
    assert set(sm) == {"subject", "other"}


def _turn_texts(transcript):
    return {t["id"]: t["text"] for t in transcript["turns"]}


def _lines(doc):
    """Every {turn_id,start,end,quote|text} line reference in a report."""
    out = []
    for g in doc["globals"]:
        out += g["onolys"]["evidence"] + g["explanation"]["onolys_lines"]
    for b in doc["behaviours"]:
        out += b["instances"] + b["explanation"]["onolys_lines"]
    for t in doc["tips"]:
        q = t["quote"]
        out.append({**q, "quote": q["text"]})
    return out


def test_every_report_quote_is_a_transcript_substring(report_doc, transcript):
    texts = _turn_texts(transcript)
    lines = _lines(report_doc)
    assert lines, "fixture has no quotes at all"
    for ln in lines:
        text = texts[ln["turn_id"]]
        assert text[ln["start"]:ln["end"]] == ln["quote"], ln


def test_tips_are_clinician_turns_and_at_least_three(report_doc, transcript):
    sm = load("speaker_map.json")
    by_id = {t["id"]: t for t in transcript["turns"]}
    assert len(report_doc["tips"]) >= 3
    for t in report_doc["tips"]:
        assert by_id[t["quote"]["turn_id"]]["speaker"] == sm["subject"]
    assert [t["rank"] for t in report_doc["tips"]] == list(range(1, len(report_doc["tips"]) + 1))


def test_run_info_entries_are_run_info(report_doc):
    from onolys_engine.implementation.scoring.provenance import RunInfo

    ri = report_doc["run_info"]
    assert set(ri) == {"evaluation", "miti"}
    RunInfo.model_validate(ri["evaluation"])
    RunInfo.model_validate(ri["miti"])


def test_schema_lives_next_to_result_schema():
    assert SCHEMA_PATH.parent == SCHEMA_PATH.parent / "." and SCHEMA_PATH.name == "report.schema.json"
    assert (SCHEMA_PATH.parent / "miti-result.schema.json").is_file()
