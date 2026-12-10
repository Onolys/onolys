"""Native admission, slot limits and exactly-once group accounting in Firestore."""

from datetime import UTC, datetime, timedelta

import pytest
from helpers.scheduler import finish, group, provider, tick

from onolys_eval_backend.constants import CODING_TASK, DETECT_ENGINE, DETECTION_TASK
from onolys_eval_backend.scheduler.tick import run_tick

pytestmark = pytest.mark.emulator


def test_admitted_cells_pin_the_run_task_and_model_kind(native_services):
    s = native_services
    rid = group(s, task=DETECTION_TASK, model_id="typesafe")
    tick(s, rid)
    (cell,) = s.repository.list_cells(rid)
    assert (cell.engine, cell.task, cell.model_kind) == (DETECT_ENGINE, DETECTION_TASK, "classifier")
    assert cell.route_snapshot.route.litellm_id == "typesafe/jev-1.14.0"
    coding = group(s)
    tick(s, coding)
    (cell,) = s.repository.list_cells(coding)
    assert cell.task == CODING_TASK


def test_successor_is_queued_before_ownership_or_cell_creation(native_services, monkeypatch):
    s = native_services
    rid = group(s)
    assert [(task.kind, task.payload) for task in s.queue.transport.pending] == [
        ("tick", {"eval_run_id": rid, "n": 1}),
    ]
    observed = []
    claim = s.repository.claim_tick

    def inspect(*args):
        observed.append([(task.kind, task.payload) for task in s.queue.transport.pending])
        assert s.repository.get_run(rid).get("tick_owner") is None
        assert not s.repository.list_cells(rid)
        return claim(*args)

    monkeypatch.setattr(s.repository, "claim_tick", inspect)
    assert tick(s, rid) == "ran"
    assert observed == [[("tick", {"eval_run_id": rid, "n": 1}),
                         ("tick", {"eval_run_id": rid, "n": 2})]]
    assert len(s.repository.list_cells(rid)) == 1


def test_each_session_runs_serially_and_usage_is_folded_once(native_services):
    s = native_services
    rid = group(s, sessions=2, repeats=3)
    calls = 0
    for _ in range(3):
        tick(s, rid)
        pending = [cell for cell in s.repository.list_cells(rid) if cell.status == "pending"]
        assert len(pending) == 2 and len({cell.sid for cell in pending}) == 2
        for cell in pending:
            saved = finish(s, cell, usage={"input_tokens": 10, "output_tokens": 2, "cost_usd": .25})
            calls += saved.usage["calls"]
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["status"] == "done" and saved["done_units"] == 6
    assert saved["usage"] == {"input_tokens": 60, "output_tokens": 12, "calls": calls, "cost_usd": 1.5}
    assert saved["cost_usd_est"] == 1.5
    assert tick(s, rid) == "noop" and s.repository.get_run(rid) == saved
    assert s.repository.get_slots(provider(s, rid))["holders"] == {}


def test_duplicate_and_stale_ticks_do_not_admit_twice(native_services):
    s = native_services
    rid = group(s)
    assert run_tick(s, rid, 1) == "ran"
    snapshot = s.repository.get_run(rid)
    assert run_tick(s, rid, 1) == "noop"
    assert run_tick(s, rid, 0) == "noop"
    assert s.repository.get_run(rid) == snapshot
    assert len(s.repository.list_cells(rid)) == 1


def test_failed_admission_releases_capacity(native_services, monkeypatch):
    s = native_services
    rid = group(s)
    monkeypatch.setattr(s.repository, "admit_cell", lambda *args: False)
    tick(s, rid)
    assert not s.repository.list_cells(rid)
    assert s.repository.get_slots(provider(s, rid))["holders"] == {}


def test_terminal_router_failure_advances_without_repeating_paid_cell(native_services):
    s = native_services
    rid = group(s, repeats=3)
    tick(s, rid)
    cell = s.repository.list_cells(rid)[0]
    finish(s, cell, "failed", error="upstream_unavailable", usage={"input_tokens": 10})
    tick(s, rid)
    cells = s.repository.list_cells(rid)
    assert len(cells) == 2 and {cell.repeat for cell in cells} == {0, 1}
    final = next(cell for cell in cells if cell.status == "pending")
    finish(s, final)
    tick(s, rid)
    finish(s, next(cell for cell in s.repository.list_cells(rid) if cell.status == "pending"))
    tick(s, rid)
    saved = s.repository.get_run(rid)
    assert saved["status"] == "partial"
    assert (saved["done_units"], saved["failed_units"]) == (2, 1)


@pytest.mark.parametrize("before_save", [True, False])
def test_late_usage_is_visible_across_terminal_fold(native_services, monkeypatch, before_save):
    s, stamp = native_services, datetime.now(UTC)
    repo = s.repository
    rid = group(s)
    tick(s, rid)
    [cell] = repo.list_cells(rid)
    first_end = stamp + timedelta(seconds=1)
    later = stamp + timedelta(seconds=2)
    assert repo.claim_cell(cell.cell_id, "old", stamp, first_end) == "claimed"
    assert repo.claim_cell(cell.cell_id, "new", later, later + timedelta(seconds=30)) == "claimed"
    paid = {"calls": 1, "input_tokens": 5, "output_tokens": 2, "cost_usd": .25}
    final = {"status": "done", "report": {"kept": True}, "usage": paid}
    assert repo.finish_cell(cell.cell_id, "new", 2, final, now=later)
    stale = {"status": "failed", "error_code": "internal_error", "usage": paid}
    if before_save:
        save_tick = repo.save_tick

        def write_before_fold(run_id, owner, updates, folded_ids, prices):
            if folded_ids:
                assert not repo.finish_cell(cell.cell_id, "old", 1, stale, now=later)
            return save_tick(run_id, owner, updates, folded_ids, prices)

        monkeypatch.setattr(repo, "save_tick", write_before_fold)
    assert tick(s, rid) == "ran"
    if not before_save:
        assert not repo.finish_cell(cell.cell_id, "old", 1, stale, now=later)
    assert not repo.retry_cell(cell.cell_id, "old", 1, paid)
    assert not repo.retry_cell(cell.cell_id, "new", 2, paid)
    saved = repo.get_cell(cell.cell_id)
    assert saved.status == "done" and saved.report == {"kept": True} and saved.error_code is None
    assert saved.usage == {"calls": 2, "input_tokens": 10, "output_tokens": 4, "cost_usd": .5}
    assert set(saved.attempt_usage) == {"1", "2"}
    run = repo.get_run(rid)
    assert run["status"] == "done" and run["done_units"] == 1 and run["failed_units"] == 0
    assert run["usage"] == saved.usage
    assert run["cost_usd_est"] == .5



def test_unfolded_legacy_usage_is_accounted_once_with_the_next_attempt(native_services):
    s = native_services
    rid = group(s)
    repo = s.repository
    tick(s, rid)
    [cell] = repo.list_cells(rid)
    first = {"calls": 1, "input_tokens": 10, "output_tokens": 2, "cost_usd": .20}
    repo.cells.document(cell.cell_id).update({"attempt": 1, "usage": first})
    stamp = datetime.now(UTC)
    assert repo.claim_cell(cell.cell_id, "worker", stamp, stamp + timedelta(seconds=30)) == "claimed"
    new = {"calls": 2, "input_tokens": 5, "output_tokens": 1, "cost_usd": .30}
    assert repo.finish_cell(cell.cell_id, "worker", 2, {"status": "done", "usage": new})
    saved = repo.get_cell(cell.cell_id)
    assert saved.usage == {"calls": 3, "input_tokens": 15, "output_tokens": 3, "cost_usd": .50}
    assert saved.attempt_usage == {"2": new}
    assert repo.get_run(rid)["usage"]["calls"] == 0
    assert tick(s, rid) == "ran"
    rolled_up = repo.get_run(rid)
    assert rolled_up["status"] == "done"
    assert rolled_up["usage"] == saved.usage and rolled_up["cost_usd_est"] == .50
