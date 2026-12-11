"""Run detail reads: unit shape, outputs, cells and the compare split."""

import asyncio

import pytest
from helpers.app import AUTH, client
from helpers.read_runs import (
    LOW,
    detail,
    done,
    gold_with,
    lean_report,
    make_run,
    put_run,
    scores,
    two_session_services,
    units_of,
)
from helpers.runs import SEL1, SELECTION_JEV, start
from helpers.scheduler import tick
from onolys_engine import fixture_client

from onolys_eval_backend import eval_view
from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.constants import (
    CODING_TASK,
    DETECT_ENGINE,
    DETECTION_SCHEMA,
    DETECTION_TASK,
)
from onolys_eval_backend.uploads.common import write_json

pytestmark = pytest.mark.emulator


def test_detection_unit_has_metrics_and_its_own_output_without_scoring_warning(services, caplog):
    c = client(services=services)
    start(c)
    launch = start(c, task=DETECTION_TASK, engines=[])
    assert launch.status_code == 200, launch.text
    (created,) = launch.json()["runs"]
    rid = created["run_id"]
    tick(services, rid)
    (cell,) = services.repository.list_cells(rid)
    worker = CellWorker(services.repository, llm_factory=lambda _: fixture_client("miti"))
    assert asyncio.run(worker.execute(cell.cell_id)) == "done"
    (unit,) = detail(c, rid)["units"]
    assert unit["run_info"]["metrics"]["calls"] == 1
    assert "scores" not in unit and "warnings" not in unit
    assert "scores_unavailable" not in caplog.text
    output = c.get(f"/v1/runs/{rid}/units/{cell.cell_id}/output", headers=AUTH)
    assert output.json()["schema"] == DETECTION_SCHEMA
    summaries = c.get("/v1/runs", headers=AUTH).json()["runs"]
    assert {row["task"] for row in summaries} == {CODING_TASK, DETECTION_TASK}


@pytest.mark.parametrize(("selection", "model", "probabilities", "speaker", "role"), [
    (SELECTION_JEV, "typesafe/jev-1.14.0", {"clinician": .99, "client": .01},
     "therapist", "clinician"),
    (SEL1, "claude/claude-sonnet-5-5", None, "speaker 2", "client"),
])
def test_saved_detection_unit_displays_roles_for_chat_and_classifier(
    services, selection, model, probabilities, speaker, role,
):
    c = client(services=services)
    rid, by = make_run(c, task=DETECTION_TASK, engines=[], selection=selection)
    repo = services.repository
    saved = {
        "schema": DETECTION_SCHEMA, "model": model, "first_speaker_is": "clinician",
        "expected": "therapist", "predicted": speaker, "correct": speaker == "therapist",
    }
    if probabilities is not None:
        saved["probabilities"] = probabilities
    unit_id = put_run(services, rid, by["one"], repo.get_run(rid)["combo_key"],
                      engine=DETECT_ENGINE, report=saved)

    response = c.get(f"/v1/runs/{rid}/units/{unit_id}/output", headers=AUTH)
    assert response.status_code == 200, response.text
    assert response.json() == {**saved, "expected": "clinician", "predicted": role}
    assert repo.get_report(unit_id) == saved


def test_run_summary_exposes_the_single_engine_combo_and_identity_fields(services):
    c = client(services=services)
    rid, _ = make_run(c)
    saved = services.repository.get_run(rid)
    summary = c.get("/v1/runs", headers=AUTH).json()["runs"][0]
    for field in ("engine", "combo", "combo_key", "launch_id", "session_count", "failed_units",
                  "engine_version", "engine_git_sha", "eval_git_sha"):
        assert field in summary and summary[field] == saved[field], field
    assert "session_set_hash" in summary
    for old in ("engines", "combos", "selection", "engine_versions", "resolved_combos",
                "base_preset", "combo_keys", "combo_labels"):
        assert old not in summary
    projected = detail(c, rid)
    assert projected["combo_key"] == saved["combo_key"]
    assert projected["input"] == summary["input"] == saved["input"]
    assert projected["running_units"] == 0 and projected["queued_units"] > 0
    assert "route_snapshot" not in projected and "route_snapshot" not in summary


def test_unit_shape_ids_and_never_inline_output(services):
    c = client(services=services)
    rid, by = make_run(c)
    sid = by["one"]
    run_id = done(services, rid, sid, LOW, scores(question=2), usage={
        "input_tokens": 10, "output_tokens": 5, "calls": 1, "cost_usd": 0.25})
    body = detail(c, rid)
    (ai,) = body["units"]
    assert units_of(body, engine="human") == []
    assert ai["unit_id"] == run_id and ai["run_id"] == run_id
    assert services.repository.get_cell(run_id).sid == sid
    assert (ai["session_id"], ai["attempt"], ai["repeat"], ai["combo_key"]) == ("one", 0, 0, LOW)
    assert ai["combo"] == body["combo"] and ai["error_code"] is None
    assert ai["status"] == "done" and ai["cost_usd_est"] == 0.25
    assert ai["run_info"]["usage"]["input_tokens"] == 10
    for unit in body["units"]:
        assert "output" not in unit and "output_ref" not in unit
    assert "runs/" not in str(body)


def test_output_is_served_from_the_report_doc_or_gold(services):
    c = client(services=services)
    rid, by = make_run(c)
    sid = by["one"]
    report = lean_report(scores(question=1))
    run_id = put_run(services, rid, sid, LOW, report=report)
    url = f"/v1/runs/{rid}/units/{{}}/output"
    assert c.get(url.format(run_id)).status_code == 401
    assert c.get(url.format(run_id), headers=AUTH).json() == report
    assert c.get(url.format(f"human-{sid}"), headers=AUTH).status_code == 404
    claims = {"sub": "outsider", "email": "o@example.com", "email_verified": True}
    outsider = client(services=services, claims=claims)
    assert outsider.get(url.format(run_id), headers=AUTH).status_code == 403


def test_large_report_is_resolved_through_its_blob_pointer(services):
    c = client(services=services)
    rid, by = make_run(c)
    report = {**lean_report(scores()), "pad": "x" * 600_000}
    run_id = put_run(services, rid, by["one"], LOW, report=report)
    stored = services.repository.get_cell(run_id)
    assert stored.report_pointer is not None and stored.report is None
    assert c.get(f"/v1/runs/{rid}/units/{run_id}/output", headers=AUTH).json() == report


def test_output_rejects_unknown_foreign_and_malformed_units(services):
    c = client(services=services)
    rid, by = make_run(c)
    other_rid, other_by = make_run(c, allow_duplicates=True)
    foreign = put_run(services, other_rid, other_by["one"], LOW, report=lean_report(scores()))
    failed = put_run(services, rid, by["one"], LOW, status="failed", error="internal_error")
    for unit in [foreign, failed, "missing", "bad.id", "human-nope", f"human-{other_by['one']}x"]:
        assert c.get(f"/v1/runs/{rid}/units/{unit}/output", headers=AUTH).status_code == 404, unit
    for suffix in ["/missing", f"/{rid}/units/missing/output", "/bad.id"]:
        assert c.get("/v1/runs" + suffix, headers=AUTH).status_code == 404


def test_list_cells_shape_order_and_loaders(services):
    two_session_services(services)
    write_json(services.datasets, "datasets/synthetic/two/gold.json", gold_with("two"))
    c = client(services=services)
    rid, by = make_run(
        c, input={"dataset_id": "synthetic", "session_ids": ["two", "one"]}, repeats=3)
    # created out of order on purpose; the listing is session -> repeat -> attempt
    done(services, rid, by["one"], LOW, scores(), repeat=1, usage={
        "input_tokens": 1, "output_tokens": 2, "calls": 1, "cost_usd": 0.1})
    done(services, rid, by["two"], LOW, scores())
    svc = c.app.state.services
    cells = eval_view.list_cells(svc, rid)
    assert [(x["dataset_session_id"], x["repeat"], x["status"]) for x in cells] == [
        ("two", 0, "done"), ("two", 1, "queued"), ("two", 2, "queued"),
        ("one", 0, "queued"), ("one", 1, "done"), ("one", 2, "queued")]
    cell = cells[4]
    assert set(cell) == {"sid", "dataset_session_id", "engine", "combo_key", "repeat", "attempt",
                         "run_id", "status", "started", "ended", "error_code", "run_info", "gold_ref"}
    assert cell["sid"] == by["one"] and cell["run_info"]["cost_usd_est"] == 0.1
    assert cell["run_info"]["usage"]["output_tokens"] == 2 and cell["error_code"] is None
    assert cell["gold_ref"]["path"].startswith("gold/") and cell["gold_ref"]["sha256"]
    assert cell["started"] is not None and cell["ended"] is not None
    assert eval_view.load_report(svc, cell)["behaviours"]
    assert eval_view.load_report(svc, cells[1]) is None  # not started: no report


def test_detail_defers_compare_to_dedicated_routes(services):
    c = client(services=services)
    rid, _ = make_run(c)
    assert "compare" not in detail(c, rid)


def test_run_summary_derives_task_from_engine():
    from onolys_eval_backend.read_runs import run_summary

    assert run_summary("r1", {"engine": "miti"}, "u", b"test-secret")["task"] == "coding"
    assert run_summary("r2", {"engine": "clinician-detect"}, "u", b"test-secret")["task"] == "clinician_detection"


def test_run_summary_identifies_same_label_creators_without_revealing_email():
    from onolys_eval_backend.read_runs import run_summary

    def summary(email, uid):
        run = {"engine": "miti", "created_by": email, "owner_uid": "owner"}
        return run_summary("saved", run, uid, b"test-secret")

    mine = summary("Alice@example.com", "owner")
    same_creator = summary("alice@example.com", "viewer")
    same_label = summary("alice@example.org", "viewer")
    assert mine["created_by"] == same_creator["created_by"] == same_label["created_by"] == "alice"
    assert mine["creator_key"] == same_creator["creator_key"] != same_label["creator_key"]
    assert mine["can_manage"] and not same_creator["can_manage"]
    assert "owner_uid" not in mine and "example.com" not in str(mine)
    unknown = summary(None, "viewer")
    assert unknown["created_by"] is unknown["creator_key"] is None
