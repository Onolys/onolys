"""Clinician-detection report and kind-aware compare: loading, pairing and kind separation."""

import asyncio

import pytest
from helpers.app import AUTH, client
from helpers.native import manifest
from helpers.runs import SEL1, SEL2, SELECTION_JEV, add_second_session, saved_upload, start
from helpers.scheduler import tick
from helpers.uploads import transcript
from onolys_api.external.firestore.doc import BlobPointer
from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import fixture_client

from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.constants import DETECT_ENGINE
from onolys_eval_backend.eval_view import detection_verdict
from onolys_eval_backend.uploads.common import write_json

DETECT = {"task": "clinician_detection", "engines": []}
BASE = "/v1/compare/reports"


def launch(http, services, *, selection=SEL2, repeats=3, outcome="done", **overrides):
    """Start detection runs, admit their cells and finish them with offline model replies."""
    response = start(http, **{**DETECT, "selection": selection, "repeats": repeats, **overrides})
    assert response.status_code == 200, response.text
    ids = [row["run_id"] for row in response.json()["runs"]]
    worker = CellWorker(services.repository, llm_factory=lambda cell: fixture_client("miti"))
    for rid in ids:
        for _ in range(12):  # admission is capped per provider: tick and finish in rounds
            tick(services, rid)
            for cell in services.repository.list_cells(rid):
                if cell.status == "pending":
                    assert asyncio.run(worker.execute(cell.cell_id)) == outcome
            if services.repository.get_run(rid)["status"] == outcome:
                break
        assert services.repository.get_run(rid)["status"] == outcome
    return ids


def get(http, ids, path="/clinician-detection"):
    return http.get(BASE + path, headers=AUTH, params={"runs": ",".join(ids)})


@pytest.mark.parametrize(("report", "expected"), [
    ({"schema": "detection.v1", "correct": False}, False),
    ({"schema": "report.v1", "correct": False}, None),
    ({"schema": "detection.v1", "correct": 0}, None),
])
def test_detection_verdicts_require_the_detection_schema_and_a_boolean(report, expected):
    assert detection_verdict(report) is expected


def test_detection_runs_compare_as_a_detection_report(services, monkeypatch):
    http = client(services=services)
    selection = {field: SEL1[field] + SELECTION_JEV[field] for field in SEL1}
    ids = launch(http, services, selection=selection)
    repo = services.repository
    first, cancelled, free = repo.list_cells(ids[0])
    repo.cells.document(first.cell_id).update({
        "attempt": 2, "attempt_usage": {"1": {"calls": 1}, "2": {"calls": 1}},
        "usage": {"calls": 2, "input_tokens": 1_000_000, "cost_usd": 88.0},
        "usage_cost_usd": 0.125, "usage_unpriced": False,
    })
    repo.cells.document(cancelled.cell_id).update({
        "status": "cancelled", "attempt_usage": {"1": {"calls": 1}},
        "usage_cost_usd": 0.25, "usage_unpriced": False,
    })
    repo.cells.document(free.cell_id).update({
        "attempt_usage": {"1": {"calls": 1}}, "usage_cost_usd": 0.0, "usage_unpriced": False,
    })
    repo.update_run(ids[0], {
        "status": "partial", "done_units": 2, "completed_units": 2, "cancelled_units": 1,
    })
    per_run_reads = []
    list_cells = repo.list_cells

    def bulk_read(rid):
        per_run_reads.append(rid)
        return list_cells(rid)

    def unexpected_cell_read(*args):
        pytest.fail("Detection compare reread an individual cell or its inline report")

    monkeypatch.setattr(repo, "list_cells", bulk_read)
    monkeypatch.setattr(repo, "get_cell", unexpected_cell_read)
    monkeypatch.setattr(repo, "get_report", unexpected_cell_read)
    listed = get(http, ids, "")
    assert listed.status_code == 200, listed.text
    assert listed.json()["evaluation"] == "detection"
    assert listed.json()["tabs"] == [{"id": "clinician-detection", "title": "Clinician detection"}]
    assert per_run_reads == []
    body = get(http, ids)
    assert body.status_code == 200, body.text
    assert sorted(per_run_reads) == sorted(ids)
    out = body.json()
    assert [s["id"] for s in out["sections"]] == ["leaderboard", "sessions", "session-cost"]
    board, grid, costs = out["sections"]
    assert board["chart"]["use"] == "table.ranked"
    assert not board["collapsed"]
    assert grid["chart"] == {"use": "table.detection-session", "with": {}}
    assert costs["chart"] == {"use": "table.detection-session", "with": {"cost": True}}
    assert all(section["collapsed"] and section["caption"] == "" for section in (grid, costs))
    assert {(r["metric"], r["combo"]) for r in board["rows"]} == {
        (m, k) for m in ("clinician_detection_accuracy", "detection_cost", "ops_failures")
        for k in ids}
    for row in board["rows"]:
        if row["metric"] == "clinician_detection_accuracy":
            assert 0.0 <= row["value"] <= 1.0 and row["n"] == 1 and row["of"] == 1
    assert {(r["session"], r["combo"]) for r in grid["rows"]} == {
        (s, k) for s in out["meta"]["session_labels"] for k in ids}
    assert not any(row["best"] for row in grid["rows"])
    assert all(len(row["extra"]["labels"]) == row["n"] for row in grid["rows"])
    assert {(r["session"], r["combo"]) for r in costs["rows"]} == {
        (s, k) for s in out["meta"]["session_labels"] for k in ids}
    (priced_run,) = [row for row in board["rows"]
                     if row["metric"] == "detection_cost" and row["combo"] == ids[0]]
    (priced_session,) = [row for row in costs["rows"] if row["combo"] == ids[0]]
    assert priced_run["value"] == pytest.approx(0.375)
    assert priced_session["n"] == 3 and priced_session["value"] == pytest.approx(0.125)
    meta = out["meta"]
    assert meta["run_ids"] == sorted(ids) or set(meta["run_ids"]) == set(ids)
    assert all(c["engine"] == DETECT_ENGINE for c in meta["combos"])
    assert {c["model"] for c in meta["combos"]} == {"claude", "typesafe"}
    assert meta["coverage"]["eval_status"] == "partial"
    assert (meta["coverage"]["runs_done"], meta["coverage"]["runs_total"]) == (5, 6)
    assert get(http, ids, "/nope").status_code == 404


def test_detection_and_coding_runs_cannot_be_compared(services):
    http = client(services=services)
    (detect,) = launch(http, services, selection=SEL1, repeats=1)
    coding = start(http).json()["runs"][0]["run_id"]
    for ids in ([detect, coding], [coding, detect]):
        response = get(http, ids)
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == ErrorCode.INVALID_PARAMETERS.code
        assert get(http, ids, "").status_code == 422


def test_detection_can_list_tabs_while_report_metrics_wait_for_completion(services):
    http = client(services=services)
    queued = start(http, **DETECT)
    assert queued.status_code == 200
    ids = [row["run_id"] for row in queued.json()["runs"]]
    assert get(http, ids, "").status_code == 200
    report = get(http, ids)
    assert report.status_code == 409
    assert report.json()["error"]["code"] == ErrorCode.INVALID_STATE.code


@pytest.mark.parametrize("task_args", [{}, DETECT])
def test_report_discovery_waits_for_background_input_preparation(services, task_args):
    http = client(services=services)
    queued = start(http, prepare=False, **task_args)
    assert queued.status_code == 200, queued.text
    ids = [row["run_id"] for row in queued.json()["runs"]]
    report = get(http, ids, "")
    assert report.status_code == 409, report.text
    assert report.json()["error"]["code"] == ErrorCode.INVALID_STATE.code


def test_detection_compares_only_shared_sessions(services):
    add_second_session(services)
    http = client(services=services)
    (one,) = launch(http, services, selection=SEL1, repeats=1)
    (both,) = launch(http, services, selection=SEL1, repeats=1, allow_duplicates=True,
                     input={"dataset_id": "synthetic", "session_ids": ["one", "two"]})
    response = get(http, [one, both])
    assert response.status_code == 200, response.text
    meta = response.json()["meta"]
    assert meta["session_labels"] == {"item:one": "one"}
    assert meta["header"]["progress"] == {"done_units": 2, "total_units": 2}
    assert meta["pairing"] == {"paired": 1, "of": 1}
    (two,) = launch(http, services, selection=SEL1, repeats=1,
                    input={"dataset_id": "synthetic", "session_ids": ["two"]})
    for selections in ([one, two], [both, one, two]):
        for path in ("", "/clinician-detection"):
            invalid = get(http, selections, path)
            assert invalid.status_code == 422, invalid.text
            assert invalid.json()["error"]["code"] == ErrorCode.INVALID_PARAMETERS.code


def test_compare_uses_the_saved_upload_identity_even_for_identical_content(services):
    http = client(services=services)
    saved_upload(services)
    original = services.repository.get_upload("saved")
    services.repository.create_upload("another", original)
    upload = {"upload_id": "saved"}
    (first,) = launch(http, services, selection=SEL1, repeats=1, input=upload)
    (repeat,) = launch(http, services, selection=SEL1, repeats=1, input=upload,
                       allow_duplicates=True)
    same = get(http, [first, repeat])
    assert same.status_code == 200, same.text
    assert same.json()["meta"]["session_labels"] == {"item:saved": "saved"}

    (other,) = launch(http, services, selection=SEL1, repeats=1, input={"upload_id": "another"})
    (changed,) = launch(http, services, selection=SEL1, repeats=1, input=upload, language="fr")
    for candidate in (other, changed):
        invalid = get(http, [first, candidate], "")
        assert invalid.status_code == 422, invalid.text
        assert invalid.json()["error"]["code"] == ErrorCode.INVALID_PARAMETERS.code


def test_compare_rejects_different_datasets_with_the_same_item_id(services):
    http = client(services=services)
    other = {**manifest(), "dataset_id": "another"}
    other["sessions"][0]["coded_span"]["end_turn"] = 2
    write_json(services.datasets, "datasets/another/manifest.json", other)
    write_json(services.datasets, "datasets/another/one/transcript.json", transcript())
    selections = []
    for dataset in ("synthetic", "another"):
        response = start(http, **DETECT, input={"dataset_id": dataset, "session_ids": ["one"]})
        assert response.status_code == 200, response.text
        selections.append(response.json()["runs"][0]["run_id"])
    invalid = get(http, selections, "")
    assert invalid.status_code == 422, invalid.text
    assert invalid.json()["error"]["code"] == ErrorCode.INVALID_PARAMETERS.code


def test_terminal_detection_without_two_known_speakers_has_failure_rows(services):
    data = transcript()
    data["turns"][1]["speaker"] = "unknown"
    write_json(services.datasets, "datasets/synthetic/one/transcript.json", data)
    http = client(services=services)
    ids = launch(http, services, selection=SEL1, repeats=1, outcome="failed")
    response = get(http, ids)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["meta"]["coverage"] == {
        "eval_status": "partial", "cancelled_at": None, "runs_done": 0, "runs_total": 1,
    }
    (excluded,) = report["meta"]["excluded"]
    assert excluded["failed_code"] == ErrorCode.SPEAKERS_NOT_SEPARATED.code
    board = {row["metric"]: row for row in report["sections"][0]["rows"]}
    assert board["ops_failures"]["value"] == 1
    assert board["clinician_detection_accuracy"]["na"]["reason"] == "no scored repeats"
    assert board["detection_cost"]["na"]["reason"] == "no usage recorded"


def test_detection_uses_overflow_output_and_excludes_invalid_completed_verdicts(
    services, monkeypatch,
):
    http = client(services=services)
    (rid,) = launch(http, services, selection=SEL1, repeats=3)
    repo = services.repository
    valid_blob, invalid_blob, missing_report = repo.list_cells(rid)
    valid_path, invalid_path = ("eval-reports/test/" + c.cell_id
                               for c in (valid_blob, invalid_blob))
    write_json(services.blobs, valid_path, valid_blob.report)
    services.blobs.put_bytes(invalid_path, b"{", "application/json")
    for cell, path in ((valid_blob, valid_path), (invalid_blob, invalid_path)):
        pointer = BlobPointer(key=path, uri=services.blobs.uri(path), size_bytes=1)
        repo.cells.document(cell.cell_id).update(
            {"report": None, "report_pointer": pointer.model_dump()})
    repo.cells.document(missing_report.cell_id).update({"report": None})

    def unexpected_cell_read(*args):
        pytest.fail("Reading a detection report blob must reuse the bulk-loaded cell")

    monkeypatch.setattr(repo, "get_cell", unexpected_cell_read)
    response = get(http, [rid])
    assert response.status_code == 200, response.text
    meta = response.json()["meta"]
    assert (meta["coverage"]["eval_status"], meta["coverage"]["runs_done"]) == ("partial", 1)
    assert [row["reason"] for row in meta["excluded"]] == ["unparseable", "unparseable"]


def test_up_to_four_detection_runs_compare_on_the_same_sessions(services):
    http = client(services=services)
    ids = launch(http, services, repeats=1) + launch(
        http, services, repeats=1, allow_duplicates=True)
    assert len(ids) == 4
    response = get(http, ids)
    assert response.status_code == 200, response.text
    assert len({c["label"] for c in response.json()["meta"]["combos"]}) == 4
    assert get(http, [*ids, "fifth"]).json()["error"]["code"] == ErrorCode.INVALID_PARAMETERS.code


def test_coding_drill_downs_reject_detection_runs(services):
    http = client(services=services)
    ids = launch(http, services)
    for path in ("/v1/compare/lines", "/v1/compare/line-table", "/v1/compare/reasoning",
                 "/v1/compare/globals"):
        response = http.get(path, headers=AUTH, params={"runs": ",".join(ids)})
        assert response.status_code == 422, (path, response.text)
        assert response.json()["error"]["code"] == ErrorCode.INVALID_PARAMETERS.code
