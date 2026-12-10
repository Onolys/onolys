"""Run kind: `task` on `POST /v1/runs`, planning, duplicates, cells and options."""

import pytest
from helpers.app import AUTH, client
from helpers.repository import list_runs
from helpers.runs import SEL1, SEL2, SELECTION_JEV, queued, start
from helpers.scheduler import group, tick
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.constants import DETECT_ENGINE, MAX_UNITS
from onolys_eval_backend.matrix import RunTooLarge, plan_units
from onolys_eval_backend.uploads.common import write_json

DETECT = {"task": "clinician_detection", "engines": []}


def start_detect(c, **overrides):
    return start(c, **{**DETECT, **overrides})


def _two_sessions(services):
    from helpers.native import manifest
    from helpers.uploads import transcript

    m = manifest()
    m["sessions"][0]["coded_span"]["end_turn"] = 2
    m["sessions"].append({**m["sessions"][0], "session_id": "two", "title": "Two"})
    write_json(services.datasets, "datasets/synthetic/two/transcript.json", transcript())
    write_json(services.datasets, "datasets/synthetic/manifest.json", m)


def test_detection_plans_session_x_repeat_units_one_run_per_combo(services):
    _two_sessions(services)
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
        assert (doc["task"], doc["engine"]) == ("clinician_detection", DETECT_ENGINE)
        assert (doc["total_units"], doc["session_count"], doc["repeats"]) == (6, 2, 3)
    assert {services.repository.get_run(r["run_id"])["combo_key"] for r in runs} == {
        "claude/claude-sonnet-5-5/low", "claude/claude-sonnet-5-5/high"}
    assert len(queued(services)) == 2


def test_coding_run_is_unchanged_and_stores_its_task(services):
    c = client(services=services)
    response = start(c)
    assert response.status_code == 200, response.text
    (row,) = response.json()["runs"]
    assert row["engine"] == "miti"
    doc = services.repository.get_run(row["run_id"])
    assert (doc["task"], doc["engine"]) == ("coding", "miti")


@pytest.mark.parametrize("body", [
    {"task": "clinician_detection", "engines": ["miti"]},
    {"task": "coding", "engines": []},
    {"task": "coding"},
    {"task": "clinician_detection", "engines": [DETECT_ENGINE]},
    {"task": "coding", "engines": [DETECT_ENGINE]},
    {"task": "other", "engines": ["miti"]},
])
def test_task_and_engines_must_agree(services, body):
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
    tick(services, rid)
    (cell,) = services.repository.list_cells(rid)
    assert cell.model_kind == "classifier"
    assert cell.route_snapshot.route.litellm_id == "typesafe/jev-1.14.0"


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
    assert (new["task"], new["engine"]) == ("clinician_detection", DETECT_ENGINE)


def test_history_summary_exposes_task(services):
    c = client(services=services)
    start_detect(c)
    start(c)
    rows = c.get("/v1/runs", headers=AUTH).json()["runs"]
    assert {r["task"] for r in rows} == {"coding", "clinician_detection"}


def test_admitted_cells_store_the_run_task(services):
    rid = group(services, task="clinician_detection")
    tick(services, rid)
    (cell,) = services.repository.list_cells(rid)
    assert (cell.engine, cell.task) == (DETECT_ENGINE, "clinician_detection")
    coding = group(services)
    tick(services, coding)
    (cell,) = services.repository.list_cells(coding)
    assert cell.task == "coding"


def test_options_expose_tasks_without_a_coder_model(services):
    data = client(services=services).get("/v1/options", headers=AUTH).json()
    tasks = {t["id"]: t for t in data["tasks"]}
    assert set(tasks) == {"coding", "clinician_detection"}
    assert tasks["clinician_detection"]["engines"] == []
    assert tasks["clinician_detection"]["model_kinds"] == ["chat", "classifier"]
    assert tasks["coding"]["engines"] == [e["id"] for e in data["engines"]]
    assert DETECT_ENGINE not in [e["id"] for e in data["engines"]]
