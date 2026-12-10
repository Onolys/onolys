"""Clinician-detection report and kind-aware compare: loading, pairing and kind separation."""

import asyncio
from types import SimpleNamespace

import pytest
from helpers.app import AUTH, client
from helpers.native import manifest
from helpers.runs import SEL1, SEL2, SELECTION_JEV, start
from helpers.scheduler import tick
from helpers.uploads import transcript
from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import fixture_client

from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.compare.detection import _verdict
from onolys_eval_backend.constants import DETECT_ENGINE
from onolys_eval_backend.uploads.common import write_json

DETECT = {"task": "clinician_detection", "engines": []}
BASE = "/v1/compare/reports"


def launch(http, services, *, selection=SEL2, repeats=3, **overrides):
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
                    assert asyncio.run(worker.execute(cell.cell_id)) == "done"
            if services.repository.get_run(rid)["status"] == "done":
                break
        assert services.repository.get_run(rid)["status"] == "done"
    return ids


def two_sessions(services):
    """Add a second session to the synthetic dataset."""
    m = manifest()
    m["sessions"][0]["coded_span"]["end_turn"] = 2
    m["sessions"].append({**m["sessions"][0], "session_id": "two", "title": "Two"})
    write_json(services.datasets, "datasets/synthetic/two/transcript.json", transcript())
    write_json(services.datasets, "datasets/synthetic/manifest.json", m)


def get(http, ids, path="/clinician-detection"):
    return http.get(BASE + path, headers=AUTH, params={"runs": ",".join(ids)})


@pytest.mark.parametrize(("report", "expected"), [
    ({"schema": "detection.v1", "correct": False}, False),
    ({"schema": "report.v1", "correct": False}, None),
    ({"schema": "detection.v1", "correct": 0}, None),
])
def test_detection_verdicts_require_the_detection_schema_and_a_boolean(report, expected):
    source = SimpleNamespace(report=lambda sid, cell_id: {"report": report})
    loader = SimpleNamespace(source=source)
    assert _verdict(loader, {"source_sid": "sid", "run_id": "cell"}) is expected


def test_detection_runs_compare_as_a_detection_report(services):
    http = client(services=services)
    selection = {field: SEL1[field] + SELECTION_JEV[field] for field in SEL1}
    ids = launch(http, services, selection=selection)
    listed = get(http, ids, "")
    assert listed.status_code == 200, listed.text
    assert listed.json()["evaluation"] == "detection"
    assert listed.json()["tabs"] == [{"id": "clinician-detection", "title": "Clinician detection"}]
    body = get(http, ids)
    assert body.status_code == 200, body.text
    out = body.json()
    assert [s["id"] for s in out["sections"]] == ["leaderboard", "sessions"]
    board, grid = out["sections"]
    assert board["chart"]["use"] == "table.ranked"
    assert grid["chart"] == {"use": "heatmap.grid", "with": {"rows": "session", "cols": "combo"}}
    assert {(r["metric"], r["combo"]) for r in board["rows"]} == {
        (m, k) for m in ("clinician_detection_accuracy", "detection_cost", "ops_failures")
        for k in ids}
    for row in board["rows"]:
        if row["metric"] == "clinician_detection_accuracy":
            assert 0.0 <= row["value"] <= 1.0 and row["n"] == 1 and row["of"] == 1
    assert {(r["session"], r["combo"]) for r in grid["rows"]} == {
        (s, k) for s in out["meta"]["session_labels"] for k in ids}
    meta = out["meta"]
    assert meta["run_ids"] == sorted(ids) or set(meta["run_ids"]) == set(ids)
    assert all(c["engine"] == DETECT_ENGINE for c in meta["combos"])
    assert {c["model"] for c in meta["combos"]} == {"claude", "typesafe"}
    assert meta["coverage"]["runs_done"] == meta["coverage"]["runs_total"] == 6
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


def test_detection_runs_on_different_session_sets_cannot_be_compared(services):
    two_sessions(services)
    http = client(services=services)
    (one,) = launch(http, services, selection=SEL1, repeats=1)
    (both,) = launch(http, services, selection=SEL1, repeats=1, allow_duplicates=True,
                     input={"dataset_id": "synthetic", "session_ids": ["one", "two"]})
    response = get(http, [one, both])
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == ErrorCode.INVALID_PARAMETERS.code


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
