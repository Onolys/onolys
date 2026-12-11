"""New run requests acknowledge saved rows before the worker imports the inputs."""

from datetime import UTC, datetime, timedelta

from helpers.app import AUTH, client
from helpers.runs import SEL2, queued, saved_upload, start
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.scheduler.recovery import run_sweep


def prepared(c, launch_id):
    return c.post("/tasks/prepare", headers=AUTH, json={"launch_id": launch_id})


def test_acknowledges_ordered_runs_before_reading_dataset_and_prepares_them_once(services, monkeypatch):
    c = client(services=services)
    reads = []
    get_bytes = services.datasets.get_bytes

    def track(path):
        reads.append(path)
        return get_bytes(path)

    monkeypatch.setattr(services.datasets, "get_bytes", track)
    result = start(c, selection=SEL2, prepare=False)
    assert result.status_code == 200, result.text
    body = result.json()
    ids = [run["run_id"] for run in body["runs"]]
    assert len(ids) == 2
    assert not reads
    history = c.get("/v1/runs", headers=AUTH).json()["runs"]
    assert {row["run_id"] for row in history if row["status"] == "queued"} == set(ids)
    assert [task["kind"] for task in queued(services)] == ["prepare"]
    assert all(not services.repository.get_run(rid)["sessions"] for rid in ids)
    assert prepared(c, body["launch_id"]).status_code == 200
    assert sum(path.endswith("/transcript.json") for path in reads) == 1

    assert all(services.repository.get_run(rid)["sessions"] for rid in ids)
    assert not any(services.repository.list_cells(rid) for rid in ids)
    assert prepared(c, body["launch_id"]).status_code == 200
    assert sum(path.endswith("/transcript.json") for path in reads) == 1
    assert [task["kind"] for task in queued(services)] == ["prepare", "tick", "tick"]


def test_upload_transcript_failure_is_stored_on_the_acknowledged_run(services):
    saved_upload(services)
    services.session_bucket.delete("uploads/saved/transcript.json")
    c = client(services=services)
    response = start(c, input={"upload_id": "saved"}, prepare=False)
    assert response.status_code == 200
    result = response.json()
    rid = result["runs"][0]["run_id"]

    assert prepared(c, result["launch_id"]).status_code == 200
    doc = c.get(f"/v1/runs/{rid}", headers=AUTH).json()
    assert doc["status"] == "failed"
    assert doc["error_code"] == ErrorCode.TRANSCRIPT_INVALID.code
    assert [task["kind"] for task in queued(services)] == ["prepare"]


def test_sweep_recovers_a_run_when_the_first_preparation_enqueue_failed(services, monkeypatch):
    c = client(services=services)
    with monkeypatch.context() as scoped:
        def unavailable(*args, **kwargs):
            raise RuntimeError("queue unavailable")

        scoped.setattr(services.queue, "enqueue", unavailable)
        response = start(c, prepare=False)
    assert response.status_code == 200
    body = response.json()
    now = datetime.now(UTC)
    services.repository.update_run(body["launch_id"], {
        "created_at": (now - timedelta(minutes=2)).isoformat(),
    })
    run_sweep(services)
    assert [task["kind"] for task in queued(services)] == ["prepare"]
    assert prepared(c, body["launch_id"]).status_code == 200
    assert services.repository.get_run(body["launch_id"])["sessions"]


def test_preparation_retries_transient_storage_with_same_run_ids(services, monkeypatch):
    c = client(services=services)
    response = start(c, selection=SEL2, prepare=False)
    assert response.status_code == 200
    body = response.json()
    ids = [row["run_id"] for row in body["runs"]]
    with monkeypatch.context() as scoped:
        def unavailable(_):
            raise RuntimeError("storage unavailable")

        scoped.setattr(services.datasets, "get_bytes", unavailable)
        assert prepared(c, body["launch_id"]).status_code == 503
        assert all(services.repository.get_run(rid)["status"] == "queued" for rid in ids)
        assert [task["kind"] for task in queued(services)] == ["prepare"]
    assert prepared(c, body["launch_id"]).status_code == 200
    assert all(services.repository.get_run(rid)["sessions"] for rid in ids)
    assert [task["kind"] for task in queued(services)] == ["prepare", "tick", "tick"]


def test_cancel_while_preparing_keeps_other_combinations_queued(services):
    c = client(services=services)
    response = start(c, selection=SEL2, prepare=False)
    assert response.status_code == 200
    body = response.json()
    leader, other = (row["run_id"] for row in body["runs"])
    assert c.post(f"/v1/runs/{leader}/cancel", headers=AUTH).status_code == 200
    assert prepared(c, body["launch_id"]).status_code == 200
    assert services.repository.get_run(leader)["status"] == "cancelled"
    remaining = services.repository.get_run(other)
    assert remaining["status"] == "queued" and remaining["sessions"]
    assert queued(services)[-1]["payload"]["eval_run_id"] == other
    assert [task["kind"] for task in queued(services)] == ["prepare", "tick"]
