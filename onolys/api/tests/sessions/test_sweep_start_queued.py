"""The sweep's backup pass starts queued sessions a crashed release or stale settle left waiting."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pipeline.test_first_run import RecordingQueue, _ready, mk_settings, repo  # noqa: F401
from pipeline.test_run_queue import _line_up, _run_of, _states

from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.sweep import run_sweep
from onolys_api.usage.charge import release_run_slot

pytestmark = pytest.mark.unit


def _uid() -> str:
    return "sw" + uuid.uuid4().hex[:8]


def _now() -> datetime:
    return datetime.now(UTC) + timedelta(minutes=1)


def test_sweep_starts_oldest_queued_after_a_crash_before_start(repo, settings, blobs):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    running, (older, newer) = _line_up(repo, uid, queue, 2)
    release_run_slot(repo, uid, running, _run_of(repo, uid, running).run_id)  # then "crash"
    assert _states(repo, uid, [older, newer]) == ["queued", "queued"]
    out = run_sweep(repo, blobs, queue, mk_settings(max_active_runs=1), _now())
    assert out.started == 1
    assert _states(repo, uid, [older, newer]) == ["running", "queued"]
    again = run_sweep(repo, blobs, queue, mk_settings(max_active_runs=1), _now())
    assert again.started == 0


def test_stale_queued_session_is_untouched_while_the_slot_is_busy(repo, settings, blobs):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    _, (waiting,) = _line_up(repo, uid, queue, 1)
    old = datetime.now(UTC) - timedelta(days=30)
    sessions_docs.update_session(repo, uid, waiting, {"stage_started_at": old})
    before = sessions_docs.get_session(repo, uid, waiting)
    out = run_sweep(repo, blobs, queue, mk_settings(max_active_runs=1), _now())
    assert out.started == 0 and out.settled == 0
    after = sessions_docs.get_session(repo, uid, waiting)
    assert after.state == "queued" and after.stage_started_at == before.stage_started_at


def test_batch_bounds_the_users_started_per_sweep(repo, settings, blobs):  # noqa: F811
    queue, s = RecordingQueue(), mk_settings(max_active_runs=1)
    users = []
    for _ in range(3):
        uid = _uid()
        running, (waiting,) = _line_up(repo, uid, queue, 1)
        release_run_slot(repo, uid, running, _run_of(repo, uid, running).run_id)
        users.append((uid, waiting))
    out = run_sweep(repo, blobs, queue, s, _now(), batch=2)
    assert out.started <= 2
    started = [sessions_docs.get_session(repo, u, w).state == "running" for u, w in users]
    assert sum(started) == out.started
