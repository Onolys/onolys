"""`build_report_no_rating`: schema validity, no-rating shape, run info, parity with the golden."""

import json
from dataclasses import replace

import pytest
import yaml
from helpers.report_fixtures import MITI, REPORT_SCHEMA, load
from jsonschema import Draft202012Validator

from onolys_engine.protocol import load_protocol
from onolys_engine.report.base import Tip, Warning
from onolys_engine.report.config import load_report_config
from onolys_engine.scoring.provenance import RunInfo
from onolys_engine.scoring.result import Classifier, CodedSpan, MitiResult, ResultWarning
from onolys_engine.steps.report import build_report_no_rating
from onolys_engine.transcript_v1 import Transcript

pytestmark = pytest.mark.unit

CREATED_AT = "2026-11-20T00:00:00Z"
PROTOCOL = load_protocol("miti-4.2.1")
CFG = load_report_config(MITI / "report.yaml")


def inputs():
    golden = load("report_no_rating.json")
    return {
        "protocol": PROTOCOL.data,
        "protocol_hash": PROTOCOL.hash,
        "result": MitiResult.model_validate(load("miti_result.json")),
        "params": {"n_runs": 1, "preset": "fixture", "code_version": "fixture"},
        "stt": golden["header"]["stt"],
        "tips": [Tip.model_validate(t) for t in golden["tips"]],
        "warnings": [],
        "cfg": CFG,
        "eval_info": RunInfo.model_validate(
            {**golden["run_info"]["evaluation"], "code_version": "fixture", "preset": "fixture"}
        ),
        "request_id": "req-fixture-no_rating",
        "created_at": CREATED_AT,
    }


def doc(**over):
    return json.loads(build_report_no_rating(**{**inputs(), **over}).model_dump_json())


def test_validates_against_the_report_schema():
    validator = Draft202012Validator(json.loads(REPORT_SCHEMA.read_text(encoding="utf-8")))
    errors = list(validator.iter_errors(doc()))
    assert not errors, errors[:3]


def test_matches_the_golden_payload_apart_from_provenance():
    got, want = doc(), load("report_no_rating.json")
    for d in (got, want):
        for k in ("created_at", "request_id", "run_info"):
            d.pop(k)
        for k in ("models", "preset", "code_version", "params", "protocol"):
            d["header"].pop(k)
    assert got == want


def test_classifier_is_null_for_a_run_without_decisions():
    assert doc()["classifier"] is None


def test_classifier_comes_from_the_representative_run():
    result = inputs()["result"]
    first = result.results[0]
    representative = first.model_copy(update={"run_index": 1})
    representative._classifier = Classifier.model_validate({
        "parts": [{
            "id": "p2.1", "turn_id": "t2", "start": 1, "end": 4,
            "label": "none", "probabilities": {"none": 0.8, "sr": 0.2},
        }],
        "globals": {"empathy": {"label": "3", "probabilities": {"3": 1.0}}},
    })
    result.results = [first, representative]
    result.aggregate.representative_run = 1

    assert doc(result=result)["classifier"] == representative._classifier.model_dump()


def test_run_info_has_an_evaluation_and_a_miti_part():
    ri = doc()["run_info"]
    assert set(ri) == {"evaluation", "miti"}
    assert ri["evaluation"]["code_version"] == "fixture" and ri["evaluation"]["preset"] == "fixture"
    assert ri["miti"] == inputs()["result"].run_info.model_dump(mode="json")


def test_layout_follows_report_yaml():
    want = yaml.safe_load((MITI / "report.yaml").read_text(encoding="utf-8"))["sections"]
    got = doc()["layout"]
    assert [e["section"] for e in got] == [s["id"] for s in want]
    assert [e["title"] for e in got] == [s["label"] for s in want]


def test_disabled_section_is_left_out_of_the_layout():
    secs = [replace(s, enabled=False) if s.id == "tips" else s for s in CFG.sections]
    r = build_report_no_rating(**{**inputs(), "cfg": replace(CFG, sections=secs)})
    assert "tips" not in [e.section for e in r.layout]


def test_no_rating_nulls_and_skipped():
    d = doc()
    assert d["aggregates"] == {"globals_compared": 0, "avg_abs_global_difference": None,
                               "within_one_share": None, "counts_flagged": None}
    assert d["reasons_audit"] == {"status": "skipped", "items": []}
    assert d["header"]["has_clinician_rating"] is False
    assert d["header"]["rating_coverage"] == {"rated": 0, "total": 14}
    assert all(r["clinician"]["value"] is None for r in d["scorecard"])
    assert all(r["diff"]["status"] == "not_rated" for r in d["scorecard"])
    assert len(d["tips"]) >= 3 and d["method"]["statement"]
    assert all(s["clinician"] is None for s in d["summaries"])


def test_explanations_are_onolys_only():
    d = doc()
    for g in d["globals"]:
        assert g["explanation"]["body"][0].startswith("Onolys scored ")
        assert g["explanation"]["clinician_support_lines"] == []
        assert g["clinician"] == {"value": None, "reason": None, "example": None}
    for b in d["behaviours"]:
        assert b["explanation"]["body"] == [f"Onolys counted {b['onolys_count']['mean']:g}."]
        assert b["clinician_count"] is None


def test_header_fields():
    kw = inputs()
    h = doc()["header"]
    assert h["stt"] == kw["stt"] and h["preset"] == "fixture" and h["code_version"] == "fixture"
    assert h["protocol"]["pack_hash"] == PROTOCOL.hash
    assert h["protocol"]["label"] == "MITI 4.2.1"
    assert h["n_runs"] == kw["result"].n_runs and h["subject_speaker"] == kw["result"].subject_speaker
    assert h["models"] == {n: r.litellm_id for n, r in kw["result"].run_info.routes.items()}


def test_text_only_transcript_has_null_stt():
    r = build_report_no_rating(**{**inputs(), "stt": None})
    assert r.header.stt is None


def test_span_reaches_the_header():
    kw = inputs()
    span = CodedSpan(start_ms=60000, end_ms=1260000)
    result = kw["result"].model_copy(update={"coded_span": span})
    r = build_report_no_rating(**{**kw, "result": result})
    assert r.header.coded_span.start_ms == 60000 and r.header.coded_span.end_ms == 1260000


def test_method_comes_from_report_yaml():
    m = doc()["method"]
    assert m["statement"] == CFG.method.statement
    assert set(m) == {"statement", "limits"}
    assert "Compare this reading with your own judgment." in CFG.method.limits
    assert m["limits"] == CFG.method.limits


def test_extra_warnings_are_passed_through_and_deduped():
    w = [Warning(code="fewer_tips"), Warning(code="fewer_tips")]
    assert [x["code"] for x in doc(warnings=w)["warnings"]].count("fewer_tips") == 1


def _with_run(result, **update):
    run = result.results[0].model_copy(update=update)
    return result.model_copy(update={"results": [run, *result.results[1:]]})


def test_tone_violating_global_reason_is_withheld_with_a_warning():
    result = inputs()["result"]
    run = result.results[0]
    g = next(iter(run.globals))
    bad = run.globals[g].model_copy(update={"reason": "That was a mistake."})
    d = doc(result=_with_run(result, globals={**run.globals, g: bad}))
    assert {"code": "reason_withheld_tone", "item_id": g} in d["warnings"]
    entry = next(x for x in d["globals"] if x["item_id"] == g)
    assert entry["onolys"]["reason"] is None
    assert "That was a mistake." not in str(d["globals"])


def test_tone_violating_instance_rationale_is_blanked_but_the_quote_stays():
    result = inputs()["result"]
    run = result.results[0]
    k = next(b for b in doc()["behaviours"] if b["instances"])["item_id"]
    insts = [i.model_copy(update={"rationale": "That was a mistake."})
             if i.counted and i.code == k else i for i in run.instances]
    d = doc(result=_with_run(result, instances=insts))
    b = next(x for x in d["behaviours"] if x["item_id"] == k)
    assert all(i["rationale"] == "" and i["quote"] for i in b["instances"])
    assert {"code": "reason_withheld_tone", "item_id": k} in d["warnings"]


def test_run_warnings_reach_the_report_deduped():
    result = inputs()["result"]
    g = next(iter(result.results[0].globals))
    warns = [ResultWarning(code="insufficient_evidence", item_id=g),
             ResultWarning(code="insufficient_evidence", item_id=g),
             ResultWarning(code="quote_not_found", detail="v1: utterance dropped")]
    d = doc(result=_with_run(result, warnings=warns))
    assert d["warnings"].count({"code": "insufficient_evidence", "item_id": g}) == 1
    assert {"code": "quote_not_found", "item_id": None} in d["warnings"]


def test_instances_are_never_truncated():
    kw = inputs()
    r = build_report_no_rating(**kw)
    res = kw["result"]
    run = next(x for x in res.results if x.run_index == res.aggregate.representative_run)
    for b in r.behaviours:
        assert b.instances_total == len(b.instances)
    assert sum(b.instances_total for b in r.behaviours) == sum(1 for i in run.instances if i.counted)


def test_scorecard_covers_the_protocols_items():
    d = doc()
    assert [r["item_id"] for r in d["scorecard"]][:4] == ["cct", "sst", "partnership", "empathy"]
    assert len(d["scorecard"]) == 14 and len(d["globals"]) == 4 and len(d["behaviours"]) == 10
    assert len(d["summaries"]) == 6


def test_run_info_holds_no_transcript_text():
    d = doc()
    transcript = Transcript.model_validate(load("transcript.json"))
    blob = json.dumps(d["run_info"])
    assert transcript.turns[0].text not in blob
    RunInfo.model_validate(d["run_info"]["evaluation"])
    RunInfo.model_validate(d["run_info"]["miti"])
