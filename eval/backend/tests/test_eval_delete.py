"""Ordered native deletion is resumable and preserves immutable shared input blobs."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

import pytest
from google.cloud.firestore import DELETE_FIELD
from helpers.app import AUTH, client
from helpers.scheduler import finish, group, provider, tick
from pydantic import ValidationError

from onolys_eval_backend.constants import DELETE_MAX_ATTEMPTS
from onolys_eval_backend.eval_delete import recover_delete, run_delete
from onolys_eval_backend.eval_group import delete_failed, pending_delete_attempt


def finished(services, status="done"):
    rid = group(services, sessions=2)
    tick(services, rid)
    if status == "cancelled":
        # Cancel while admitted cells are still waiting for a worker.
        services.repository.cancel_run(rid)
    for i, cell in enumerate(services.repository.list_cells(rid)):
        if status != "cancelled":
            outcome = "failed" if status == "failed" or (status == "partial" and i == 1) else "done"
            finish(services, cell, outcome)
        services.blobs.put_bytes(f"eval-reports/{cell.cell_id}/trace.json", b"{}", "application/json")
    tick(services, rid)
    assert services.repository.get_run(rid)["status"] == status
    return rid


def delete(services, rid, confirm=None, **kwargs):
    return client(services=services, **kwargs).post(
        f"/v1/runs/{rid}/delete", headers=AUTH,
        json={"confirm_run_id": rid if confirm is None else confirm})


@pytest.mark.parametrize(("state", "expected_attempt", "failed"), [
    ({"delete_n": 1}, 1, False),
    ({"delete_n": 1, "delete_lease_until": "2026-01-02T00:00:00+00:00"}, None, False),
    ({"delete_n": 1, "delete_lease_until": "2026-01-01T00:00:00+00:00"}, 2, False),
    ({"delete_n": 1, "delete_error": "internal_error"}, 2, False),
    ({"delete_n": DELETE_MAX_ATTEMPTS, "delete_error": "internal_error"}, None, True),
    ({"delete_n": 11, "delete_limit": 20, "delete_error": "internal_error"}, 12, False),
])
def test_delete_sequence_reserves_live_work_and_detects_exhaustion(state, expected_attempt, failed):
    run = {"status": "deleting", **state}
    assert pending_delete_attempt(run, "2026-01-01T00:00:00+00:00") == expected_attempt
    assert delete_failed(run) is failed


def test_delete_rejects_active_mismatched_unknown_and_unallowlisted(native_services):
    s = native_services
    active = group(s)
    assert delete(s, active).status_code == 409
    tick(s, active)
    assert delete(s, active).status_code == 409
    finish(s, s.repository.list_cells(active)[0])
    tick(s, active)
    rid = finished(s)
    for confirm in ("", "other"):
        assert delete(s, rid, confirm).status_code == 422
    assert delete(s, "missing").status_code == 404
    outsider = {"sub": "outsider", "email": "outsider@example.com", "email_verified": True}
    assert delete(s, rid, claims=outsider).status_code == 403
    assert s.repository.get_run(rid)["status"] == "done"


def test_accepted_delete_is_queued_and_logged_without_email(native_services, caplog):
    import logging
    s = native_services
    rid = finished(s)
    with caplog.at_level(logging.INFO):
        response = delete(s, rid)
    assert response.status_code == 202 and response.json() == {"run_id": rid, "status": "deleting"}
    task = s.queue.transport.pending[-1]
    assert (task.kind, task.payload, task.task_id) == (
        "delete", {"eval_run_id": rid, "n": 1}, f"{rid}-delete-1")
    row = next(row for row in client(services=s).get("/v1/runs", headers=AUTH).json()["runs"]
               if row["run_id"] == rid)
    assert row["status"] == "deleting" and tick(s, rid) == "noop"
    log = next(record for record in caplog.records if record.message == "eval_run_delete_requested")
    expected = hmac.new(s.config.uid_hmac_key.get_secret_value().encode(), b"alice@example.com",
                        hashlib.sha256).hexdigest()[:16]
    assert log.fields["email_hash"] == expected and "alice@example.com" not in caplog.text


@pytest.mark.parametrize("status", ["done", "partial", "failed", "cancelled"])
def test_delete_removes_only_its_cells_and_outputs_preserving_inputs(native_services, status):
    s = native_services
    rid, other = finished(s, status), finished(s)
    s.repository.update_run(other, {"launch_id": s.repository.get_run(rid)["launch_id"]})
    sibling_doc = s.repository.get_run(other)
    sibling_cells = s.repository.list_cells(other)
    cells = s.repository.list_cells(rid)
    sessions = [s.repository.get_session(cell.sid) for cell in cells]
    assert delete(s, rid).status_code == 202
    assert run_delete(s, rid, 1) == "deleted"
    assert run_delete(s, rid, 1) == "noop"
    assert s.repository.get_run(rid) is None
    for cell, session in zip(cells, sessions, strict=True):
        assert s.repository.get_cell(cell.cell_id) is None
        assert not s.blobs.exists(f"eval-reports/{cell.cell_id}/trace.json")
        assert s.repository.get_session(cell.sid) == session
        assert s.blobs.exists(session.transcript_ref.path)
    assert s.repository.list_cells(other) == sibling_cells
    assert s.repository.get_run(other) == sibling_doc
    assert all(s.blobs.exists(f"eval-reports/{cell.cell_id}/trace.json") for cell in sibling_cells)
    assert s.repository.get_slots(provider(s, other))["holders"] == {}


def test_midway_failure_keeps_group_for_retry_and_group_is_deleted_last(native_services, monkeypatch):
    s = native_services
    rid = finished(s)
    provider_name = provider(s, rid)
    for cell in s.repository.list_cells(rid):
        assert s.repository.claim_slot(provider_name, cell.cell_id, rid, 2)
    delete(s, rid)
    remove = s.repository.delete_cell
    calls = [0]

    def crash(cell):
        assert s.repository.get_run(rid) is not None
        calls[0] += 1
        if calls[0] == 1:
            assert run_delete(s, rid, 1) == "noop"
            assert delete(s, rid).status_code == 202
        if calls[0] == 2:
            raise ConnectionError("Synthetic blob failure")
        remove(cell)

    monkeypatch.setattr(s.repository, "delete_cell", crash)
    assert run_delete(s, rid, 1) == "failed"
    (remaining,) = s.repository.list_cells(rid)
    assert set(s.repository.get_slots(provider_name)["holders"]) <= {remaining.cell_id}
    saved = s.repository.get_run(rid)
    assert saved["status"] == "deleting" and saved["delete_n"] == 1
    assert s.queue.transport.pending[-1].task_id == f"{rid}-delete-2"
    monkeypatch.setattr(s.repository, "delete_cell", remove)
    assert run_delete(s, rid, 2) == "deleted"
    assert not s.repository.list_cells(rid)
    assert s.repository.get_slots(provider_name)["holders"] == {}


def test_delete_needs_only_the_cell_id_and_report_pointer(native_services):
    s = native_services
    rid = finished(s)
    cell = s.repository.list_cells(rid)[0]
    blob_key = f"overflow/{cell.cell_id}.json"
    s.blobs.put_bytes(blob_key, b"{}", "application/json")
    s.repository.cells.document(cell.cell_id).update({
        "model_kind": DELETE_FIELD,
        "report_pointer": {"key": blob_key, "uri": s.blobs.uri(blob_key), "size_bytes": 2},
    })
    with pytest.raises(ValidationError, match="model_kind"):
        s.repository.get_cell(cell.cell_id)

    assert delete(s, rid).status_code == 202
    assert run_delete(s, rid, 1) == "deleted"
    assert s.repository.get_cell(cell.cell_id) is None
    assert not s.blobs.exists(blob_key)
    assert not s.blobs.exists(f"eval-reports/{cell.cell_id}/trace.json")


def test_pending_delete_reuses_the_existing_attempt(native_services):
    s = native_services
    rid = finished(s)
    assert delete(s, rid).status_code == 202
    assert delete(s, rid).status_code == 202
    tasks = [task.task_id for task in s.queue.transport.pending if task.kind == "delete"]
    assert tasks == [f"{rid}-delete-1"]
    assert run_delete(s, rid, 2) == "noop"
    assert run_delete(s, rid, 1) == "deleted"


def test_exhausted_delete_is_visible_and_retry_gets_a_fresh_budget(native_services, monkeypatch):
    s = native_services
    rid = finished(s)
    c = client(services=s)
    detail = f"/v1/runs/{rid}"
    remove = s.repository.delete_cell

    def fail(cell):
        raise ConnectionError("Synthetic blob failure")

    monkeypatch.setattr(s.repository, "delete_cell", fail)
    assert delete(s, rid).status_code == 202
    for n in range(1, DELETE_MAX_ATTEMPTS + 1):
        assert run_delete(s, rid, n) == "failed"
        error = c.get(detail, headers=AUTH).json()["delete_error"]
        assert error == ("internal_error" if n == DELETE_MAX_ATTEMPTS else None)
        assert run_delete(s, rid, n) == "noop"

    row = next(run for run in c.get("/v1/runs", headers=AUTH).json()["runs"] if run["run_id"] == rid)
    assert row["status"] == "deleting" and row["delete_error"] == "internal_error"
    assert delete(s, rid).status_code == 202
    assert c.get(detail, headers=AUTH).json()["delete_error"] is None
    assert run_delete(s, rid, DELETE_MAX_ATTEMPTS) == "noop"
    next_attempt = DELETE_MAX_ATTEMPTS + 1
    assert run_delete(s, rid, next_attempt) == "failed"
    assert c.get(detail, headers=AUTH).json()["delete_error"] is None
    monkeypatch.setattr(s.repository, "delete_cell", remove)
    assert run_delete(s, rid, next_attempt + 1) == "deleted"
    assert c.get(detail, headers=AUTH).status_code == 404


def test_sweep_repairs_an_expired_lease_and_reports_expired_final_attempt(native_services):
    s = native_services
    rid = finished(s)
    assert delete(s, rid).status_code == 202
    before = datetime.now(UTC) - timedelta(hours=1)
    lease = before + timedelta(minutes=15)
    assert s.repository.claim_delete(rid, 1, before.isoformat(), lease.isoformat())
    assert run_delete(s, rid, 1) == "noop"
    doc = s.repository.get_run(rid)
    recover_delete(s, rid, doc, before + timedelta(minutes=1))
    assert s.queue.transport.pending[-1].task_id == f"{rid}-delete-1"
    now = datetime.now(UTC)
    recover_delete(s, rid, doc, now)
    assert s.queue.transport.pending[-1].task_id.startswith(f"{rid}-delete-2-recover-")

    s.repository.update_run(rid, {"delete_n": DELETE_MAX_ATTEMPTS})
    recover_delete(s, rid, s.repository.get_run(rid), now)
    view = client(services=s).get(f"/v1/runs/{rid}", headers=AUTH).json()
    assert view["delete_error"] == "internal_error"
    assert run_delete(s, rid, DELETE_MAX_ATTEMPTS) == "noop"


def test_deletion_status_does_not_read_units(native_services, monkeypatch):
    from onolys_eval_backend import eval_view

    s = native_services
    rid = finished(s)
    assert delete(s, rid).status_code == 202

    def unreadable_units(*_args):
        pytest.fail("Deletion status attempted to read potentially removed units")

    monkeypatch.setattr(eval_view, "build_units", unreadable_units)
    c = client(services=s)
    path = f"/v1/runs/{rid}"
    for failure in (None, "internal_error"):
        if failure:
            s.repository.update_run(rid, {"delete_n": DELETE_MAX_ATTEMPTS, "delete_error": failure})
        response = c.get(path, headers=AUTH)
        assert response.status_code == 200
        detail = response.json()
        assert detail["status"] == "deleting" and detail["delete_error"] == failure
        assert detail["units"] == []
        assert detail["running_units"] == detail["queued_units"] == 0


def test_cancel_returns_not_found_if_a_pending_delete_removes_the_run(native_services, monkeypatch):
    s = native_services
    rid = finished(s)
    assert delete(s, rid).status_code == 202
    original_cancel = s.repository.cancel_run

    def cancel_then_delete(run_id, at):
        cancelled = original_cancel(run_id, at)
        assert run_delete(s, run_id, 1) == "deleted"
        return cancelled

    monkeypatch.setattr(s.repository, "cancel_run", cancel_then_delete)
    response = client(services=s).post(f"/v1/runs/{rid}/cancel", headers=AUTH)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_authenticated_task_route_dispatches_native_delete(native_services):
    s = native_services
    rid = finished(s)
    delete(s, rid)
    c = client(services=s)
    assert c.post("/tasks/delete", json={"eval_run_id": rid, "n": 1}).status_code == 401
    assert c.post("/tasks/delete", headers=AUTH,
                  json={"eval_run_id": rid, "n": 1}).status_code == 200
    assert s.repository.get_run(rid) is None
