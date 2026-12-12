"""Run kind, planning, and duplicate handling through `POST /v1/runs`."""

from dataclasses import replace

import pytest
from helpers.app import AUTH, client
from helpers.repository import list_runs
from helpers.runs import (
    SEL1,
    SEL2,
    SELECTION_JEV,
    add_second_session,
    preparation_error,
    queued,
    start,
)
from helpers.uploads import transcript
from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import CLINICIAN_DETECTION_PIPELINE, Engine

from onolys_eval_backend.constants import DETECT_ENGINE, MAX_UNITS
from onolys_eval_backend.matrix import RunTooLarge, plan_units
from onolys_eval_backend.uploads.common import write_json

DETECT = {"task": "clinician_detection", "engines": []}


def start_detect(c, **overrides):
    return start(c, **{**DETECT, **overrides})


def test_detection_plans_session_x_repeat_units_one_run_per_combo(services):
    add_second_session(services)
    c = client(services=services)
    response = start_detect(
        c, selection=SEL2, repeats=3,
        input={"dataset_id": "synthetic", "session_ids": ["one", "two"]},
    )
    assert response.status_code == 200, response.text
    runs = response.json()["runs"]
    assert len(runs) == 2
    assert {r["engine"] for r in runs} == {DETECT_ENGINE}
    for row in runs:
        doc = services.repository.get_run(row["run_id"])
        assert doc["engine"] == DETECT_ENGINE
        assert doc["protocol_version"] is None
        assert (doc["total_units"], doc["session_count"], doc["repeats"]) == (6, 2, 3)
    assert {services.repository.get_run(r["run_id"])["combo_key"] for r in runs} == {
        "claude/claude-sonnet-5-5/low", "claude/claude-sonnet-5-5/high"}
    assert len(queued(services)) == 2


def test_coding_run_stores_its_selected_engine(services):
    c = client(services=services)
    response = start(c)
    assert response.status_code == 200, response.text
    (row,) = response.json()["runs"]
    assert row["engine"] == "miti"
    doc = services.repository.get_run(row["run_id"])
    assert doc["engine"] == "miti"
    assert doc["protocol_version"] == "4.2.1"


@pytest.mark.parametrize("body", [
    {"task": "clinician_detection", "engines": ["miti"]},
    {"task": "coding", "engines": []},
    {"task": "coding"},
    {"engines": ["miti"]},
    {"task": "clinician_detection", "engines": [DETECT_ENGINE]},
    {"task": "coding", "engines": [DETECT_ENGINE]},
    {"task": "other", "engines": ["miti"]},
])
def test_requires_task_and_validates_its_engines(services, body):
    c = client(services=services)
    payload = {"input": {"dataset_id": "synthetic", "session_ids": ["one"]},
               "selection": SEL1, "repeats": 1, **body}
    response = c.post("/v1/runs", headers=AUTH, json=payload)
    assert response.status_code == 422, response.text
    assert list_runs(services.repository) == {} and queued(services) == []


def test_detection_accepts_chat_and_jev_kind_combos(services):
    c = client(services=services)
    assert start_detect(c, selection=SEL1).status_code == 200
    jev = start_detect(c, selection=SELECTION_JEV)
    assert jev.status_code == 200, jev.text
    rid = jev.json()["runs"][0]["run_id"]
    doc = services.repository.get_run(rid)
    assert doc["model_kind"] == "classifier"


def test_detection_rejects_one_speaker_label_for_two_gold_roles(services):
    data = transcript()
    data["turns"][1]["speaker"] = data["turns"][0]["speaker"]
    write_json(services.datasets, "datasets/synthetic/one/transcript.json", data)
    response = start_detect(client(services=services))
    preparation_error(services, response, ErrorCode.TRANSCRIPT_INVALID)
    assert queued(services) == []


def test_chat_jev_kind_mismatch_is_still_422_for_coding(services):
    c = client(services=services)
    response = start(c, engines=["miti"], selection=SELECTION_JEV)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == ErrorCode.INVALID_PARAMETERS.code
    assert list_runs(services.repository) == {}


def test_max_units_applies_to_detection(services):
    c = client(services=services)
    ids = [f"s{i}" for i in range(MAX_UNITS // 3 + 1)]
    response = start_detect(
        c, repeats=3, input={"dataset_id": "synthetic", "session_ids": ids})
    assert response.status_code == 422, response.text
    assert list_runs(services.repository) == {}
    combo = {"model": "m", "tier": "t", "effort": "e"}
    with pytest.raises(RunTooLarge):
        plan_units([{"session_id": i} for i in ids], [DETECT_ENGINE], [combo], 3)


def test_duplicate_check_covers_detection_and_keeps_kinds_apart(services):
    c = client(services=services)
    assert start_detect(c).status_code == 200
    preparation_error(services, start_detect(c), ErrorCode.CONFLICT)
    again = start_detect(c)
    assert again.status_code == 409, again.text
    (match,) = again.json()["error"]["matches"]
    assert match["engine"] == DETECT_ENGINE
    assert start(c).status_code == 200  # coding run with the same inputs is not a duplicate
    assert start_detect(c, allow_duplicates=True).status_code == 200


def test_rerun_of_detection_run_keeps_its_task(services):
    c = client(services=services)
    rid = start_detect(c).json()["runs"][0]["run_id"]
    response = c.post(f"/v1/runs/{rid}/rerun", headers=AUTH, json={})
    assert response.status_code == 200, response.text
    new = services.repository.get_run(response.json()["run_id"])
    assert new["engine"] == DETECT_ENGINE
    assert new["protocol_version"] is None


def test_removed_detector_is_hidden_and_rejects_new_runs_and_reruns(services, monkeypatch):
    c = client(services=services)
    rid = start_detect(c).json()["runs"][0]["run_id"]
    before = list_runs(services.repository)
    load = Engine.load
    detector = load(CLINICIAN_DETECTION_PIPELINE)
    empty = Engine(detector.folder, replace(detector.pipeline, entries=[]), None)

    def load_without_detector(cls, name):
        return empty if name == CLINICIAN_DETECTION_PIPELINE else load(name)

    monkeypatch.setattr(Engine, "load", classmethod(load_without_detector))

    response = c.get("/v1/options", headers=AUTH)
    assert response.status_code == 200, response.text
    assert [task["id"] for task in response.json()["tasks"]] == ["coding"]

    start_response = start_detect(c, allow_duplicates=True)
    rerun_response = c.post(f"/v1/runs/{rid}/rerun", headers=AUTH, json={})
    for response in (start_response, rerun_response):
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == ErrorCode.INVALID_PARAMETERS.code
    assert list_runs(services.repository) == before
