"""Auto-start after every release: the user's oldest `queued` session starts when a slot frees.

Runs against the isolated local Firestore emulator (test_first_run helpers).
"""
# ruff: noqa: F811

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers.auth import emulator_token
from starlette.testclient import TestClient

from onolys_api.external.cloud_tasks.queue import InProcessQueue, TaskPayload
from onolys_api.pipeline import reservations
from onolys_api.pipeline.run import fail_run_attempt
from onolys_api.pipeline.start import maybe_start_first_run, start_next_queued
from onolys_api.reports.docs import ReportDoc
from onolys_api.runs import docs as run_docs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions import sweep as sessions_sweep
from onolys_api.sessions.models import SessionError
from onolys_api.sessions.publication import publish_report
from onolys_api.sessions.state import advance, transition_plan
from onolys_api.tasks.errors import PermanentError
from onolys_api.tasks.handlers import HANDLER_SPECS, HandlerSpec, task_name
from onolys_api.tasks.runner import TaskRunner
from onolys_api.usage.charge import release_run_slot
from pipeline.test_first_run import (
    RecordingQueue,
    _ready,
    charge_session,
    make_client,
    mk_settings,
    rate,
    repo,  # noqa: F401  (fixture)
    user_counters,
)

pytestmark = pytest.mark.unit


def _uid() -> str:
    return "q" + uuid.uuid4().hex[:8]


def _hdr(uid: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + emulator_token(uid)}


def _line_up(repo, uid, queue, waiting=2, *, max_active=1):
    """One running session, then `waiting` ready ones queued behind it, oldest first."""
    s = mk_settings(max_active_runs=max_active)
    running = _ready(repo, uid)
    maybe_start_first_run(repo, queue, uid, running, s)
    queued = []
    for _ in range(waiting):
        sid = _ready(repo, uid)
        maybe_start_first_run(repo, queue, uid, sid, s)
        assert sessions_docs.get_session(repo, uid, sid).state == "queued"
        queued.append(sid)
    return running, queued


def _states(repo, uid, sids):
    return [sessions_docs.get_session(repo, uid, sid).state for sid in sids]


def _run_of(repo, uid, sid):
    (run,) = run_docs.list_runs(repo, uid, sid)  # exactly one run doc
    return run


def test_busy_start_from_queued_changes_nothing_and_says_queued(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    _, (waiting,) = _line_up(repo, uid, queue, 1)
    before = sessions_docs.get_session(repo, uid, waiting)
    out = reservations.start_run(
        repo, uid, waiting, "x", 1, "sha", 5,
        reservations.StartPolicy(allowed_states=("queued",)),
    )  # fmt: skip
    after = sessions_docs.get_session(repo, uid, waiting)
    assert out == "queued" and after.state == "queued"
    assert after.stage_started_at == before.stage_started_at
    assert run_docs.list_runs(repo, uid, waiting) == []


def test_start_from_queued_never_jumps_an_older_queued_session(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    running, (older, newer) = _line_up(repo, uid, queue, 2)
    release_run_slot(repo, uid, running, _run_of(repo, uid, running).run_id)
    out = reservations.start_run(
        repo, uid, newer, "x", 1, "sha", 5,
        reservations.StartPolicy(allowed_states=("queued",)),
    )  # fmt: skip
    assert out == "queued" and _states(repo, uid, [older, newer]) == ["queued", "queued"]


def test_single_release_with_two_queued_starts_only_the_oldest(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    s = mk_settings(max_active_runs=1)
    running, (older, newer) = _line_up(repo, uid, queue, 2)
    release_run_slot(repo, uid, running, _run_of(repo, uid, running).run_id)
    start_next_queued(repo, queue, s, uid)
    assert _states(repo, uid, [older, newer]) == ["running", "queued"]
    assert run_docs.list_runs(repo, uid, newer) == []
    assert _run_of(repo, uid, older).run_id in [p.run_id for p in queue.runs]
    assert user_counters(repo, uid) == (1, 0)
    start_next_queued(repo, queue, s, uid)  # slot is busy again: stops
    assert _states(repo, uid, [older, newer]) == ["running", "queued"]
    assert len(queue.runs) == 2


def test_loop_fills_every_free_slot_up_to_max_active_runs(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    _, waiting = _line_up(repo, uid, queue, 3)
    start_next_queued(repo, queue, mk_settings(max_active_runs=3), uid)
    assert _states(repo, uid, waiting) == ["running", "running", "queued"]
    assert user_counters(repo, uid) == (3, 0)


def test_nothing_queued_is_a_noop(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    start_next_queued(repo, queue, mk_settings(), uid)
    assert queue.calls == [] and user_counters(repo, uid) == (0, 0)


def test_two_releases_committed_concurrently_start_one_per_free_slot(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    s = mk_settings(max_active_runs=2)
    first, second = _ready(repo, uid), _ready(repo, uid)
    for sid in (first, second):
        maybe_start_first_run(repo, queue, uid, sid, s)
    waiting = []
    for _ in range(2):
        sid = _ready(repo, uid)
        maybe_start_first_run(repo, queue, uid, sid, s)
        waiting.append(sid)
    assert _states(repo, uid, waiting) == ["queued", "queued"]
    runs = {sid: _run_of(repo, uid, sid).run_id for sid in (first, second)}
    barrier = threading.Barrier(2)

    def release(sid):
        barrier.wait(timeout=30)
        release_run_slot(repo, uid, sid, runs[sid])
        start_next_queued(repo, queue, s, uid)

    with ThreadPoolExecutor(2) as ex:
        list(ex.map(release, (first, second)))
    assert _states(repo, uid, waiting) == ["running", "running"]
    assert user_counters(repo, uid) == (2, 0)
    for sid in waiting:
        _run_of(repo, uid, sid)
    assert len([p for p in queue.runs if p.sid in waiting]) == 2


def test_racing_starters_for_one_free_slot_start_exactly_one(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    s = mk_settings(max_active_runs=1)
    running, waiting = _line_up(repo, uid, queue, 2)
    release_run_slot(repo, uid, running, _run_of(repo, uid, running).run_id)
    barrier = threading.Barrier(2)

    def go(_):
        barrier.wait(timeout=30)
        start_next_queued(repo, queue, s, uid)

    with ThreadPoolExecutor(2) as ex:
        list(ex.map(go, range(2)))
    assert _states(repo, uid, waiting) == ["running", "queued"]
    assert user_counters(repo, uid) == (1, 0)
    assert len(run_docs.list_runs(repo, uid, waiting[0])) == 1


# ---------------------------------------------------------------- release paths


def _runner(repo, queue, settings, run_fn):
    """A runner whose `run` handler is `run_fn` and whose releases start the next queued."""
    return TaskRunner(
        repo, InProcessQueue(task_name_fn=task_name),
        handlers={
            "run": HandlerSpec(step="run", scope="run", failure_stage=HANDLER_SPECS["run"].failure_stage,
                               complete_claim=False).bind(run_fn),
            "delete": HandlerSpec(claim=False).bind(lambda ctx: None),
        },
        advance=advance, fail_run=fail_run_attempt,
        after_release=lambda uid: start_next_queued(repo, queue, settings, uid),
    )  # fmt: skip


def _publish(ctx):
    publish_report(
        ctx.run_attempt, ReportDoc(version=0, run_id=ctx.payload.run_id, report={}), {},
        lambda v: transition_plan(to="report_ready", step=None, latest_report_version=v),
    )


def _deliver(runner, uid, sid, run_id, kind="run"):
    return runner.handle(TaskPayload(kind=kind, uid=uid, sid=sid, run_id=run_id))


def _assert_second_started(db, queue, uid, running, waiting):
    assert _states(db, uid, [waiting]) == ["running"]
    assert _run_of(db, uid, waiting).run_id in [p.run_id for p in queue.runs]
    assert user_counters(db, uid) == (1, 0)


def test_finish_starts_the_next_queued_session(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    s = mk_settings(max_active_runs=1)
    running, (waiting,) = _line_up(repo, uid, queue, 1)
    r = _deliver(_runner(repo, queue, s, _publish), uid, running, _run_of(repo, uid, running).run_id)
    assert r.outcome == "done"
    assert sessions_docs.get_session(repo, uid, running).state == "report_ready"
    _assert_second_started(repo, queue, uid, running, waiting)


def test_run_failure_starts_the_next_queued_session(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    s = mk_settings(max_active_runs=1)
    running, (waiting,) = _line_up(repo, uid, queue, 1)

    def boom(ctx):
        raise PermanentError("upstream_unavailable")

    r = _deliver(_runner(repo, queue, s, boom), uid, running, _run_of(repo, uid, running).run_id)
    assert r.outcome == "failed"
    assert sessions_docs.get_session(repo, uid, running).state == "failed"
    _assert_second_started(repo, queue, uid, running, waiting)


def test_stale_run_failure_starts_the_next_queued_session(repo):  # noqa: F811
    from datetime import UTC, datetime, timedelta

    uid, queue = _uid(), RecordingQueue()
    s = mk_settings(max_active_runs=1)
    running, (waiting,) = _line_up(repo, uid, queue, 1)
    run_id = _run_of(repo, uid, running).run_id
    assert sessions_sweep.fail_stale_session(
        repo, uid, running, "running", datetime.now(UTC) + timedelta(days=1),
        SessionError(code="run_failed", step="run", kind="transient"), release_runs=True,
    )  # fmt: skip
    assert _states(repo, uid, [waiting]) == ["queued"]  # the sweep itself has no queue
    r = _deliver(_runner(repo, queue, s, _publish), uid, running, run_id)
    assert r.outcome == "duplicate"  # the run is already failed
    _assert_second_started(repo, queue, uid, running, waiting)


def test_delete_task_starts_the_next_queued_session(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    s = mk_settings(max_active_runs=1)
    running, (waiting,) = _line_up(repo, uid, queue, 1)
    release_run_slot(repo, uid, running, _run_of(repo, uid, running).run_id)
    _deliver(_runner(repo, queue, s, _publish), uid, running, None, kind="delete")
    assert _states(repo, uid, [waiting]) == ["running"]


def test_cancel_route_starts_the_next_queued_session(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    running, (waiting,) = _line_up(repo, uid, queue, 1)
    app = make_client(repo, mk_settings(max_active_runs=1), queue)
    with TestClient(app) as client:
        r = client.post(f"/v1/sessions/{running}/cancel", headers=_hdr(uid))
    assert r.status_code == 200, r.text
    assert sessions_docs.get_session(repo, uid, running).state == "cancelled"
    _assert_second_started(repo, queue, uid, running, waiting)


def test_cancelling_a_queued_session_frees_nothing_and_starts_nothing(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    running, (older, newer) = _line_up(repo, uid, queue, 2)
    app = make_client(repo, mk_settings(max_active_runs=1), queue)
    with TestClient(app) as client:
        assert client.post(f"/v1/sessions/{older}/cancel", headers=_hdr(uid)).status_code == 200
    assert _states(repo, uid, [running, older, newer]) == ["running", "cancelled", "queued"]
    assert user_counters(repo, uid) == (1, 0)


def test_delete_route_starts_the_next_queued_session(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    running, (waiting,) = _line_up(repo, uid, queue, 1)
    app = make_client(repo, mk_settings(max_active_runs=1), queue)
    with TestClient(app) as client:
        r = client.delete(f"/v1/sessions/{running}", headers=_hdr(uid))
    assert r.status_code == 204, r.text
    _assert_second_started(repo, queue, uid, running, waiting)


class FailFirstRunEnqueue(RecordingQueue):
    """Refuses the first run task, accepts the rest."""

    def __init__(self) -> None:
        super().__init__()
        self.refused = 0

    def enqueue(self, payload, delay_s=0.0):
        if payload.kind == "run" and not self.refused:
            self.refused = 1
            raise RuntimeError("queue down")
        super().enqueue(payload, delay_s)


def test_enqueue_failure_fails_that_session_refunds_and_continues(repo):  # noqa: F811
    uid, queue = _uid(), FailFirstRunEnqueue()
    s = mk_settings(max_active_runs=1)
    running, waiting = _line_up(repo, uid, RecordingQueue(), 2)
    bad, good = waiting
    charge_session(repo, uid, bad)
    assert user_counters(repo, uid) == (1, 1)
    release_run_slot(repo, uid, running, _run_of(repo, uid, running).run_id)
    start_next_queued(repo, queue, s, uid)
    failed = sessions_docs.get_session(repo, uid, bad)
    assert failed.state == "failed" and failed.error.code == "upstream_unavailable"
    assert failed.charge.state == "refunded"  # SP04 refund path
    assert _states(repo, uid, [good]) == ["running"]
    assert [p.sid for p in queue.runs] == [good]
    assert user_counters(repo, uid) == (1, 0)


# ---------------------------------------------------------------- leaked slot repaired after a queue write


def test_first_run_with_a_leaked_slot_starts_at_once(repo):  # noqa: F811
    from helpers.document_builders import take_slot

    uid, queue = _uid(), RecordingQueue()
    take_slot(repo, uid)  # a slot held by no live run
    sid = _ready(repo, uid)
    maybe_start_first_run(repo, queue, uid, sid, mk_settings(max_active_runs=1))
    assert _states(repo, uid, [sid]) == ["running"]
    assert [p.sid for p in queue.runs] == [sid]
    assert user_counters(repo, uid) == (1, 0)


def test_retry_with_a_leaked_slot_is_not_a_409_and_is_charged_and_counted_once(repo):  # noqa: F811
    from helpers.document_builders import take_slot

    from onolys_api.pipeline.start import retry_session
    from pipeline.test_retry import failed

    uid, queue = _uid(), RecordingQueue()
    sid = failed(repo, uid, step="run")
    rate(repo, uid, sid)
    charge_session(repo, uid, sid)
    take_slot(repo, uid)
    state, _ = retry_session(
        repo, repo.blobs, queue, mk_settings(max_active_runs=1), uid, sid
    )
    assert state in ("queued", "running")
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.state, s.retry_count) == ("running", 1)
    assert [p.sid for p in queue.runs] == [sid]
    assert user_counters(repo, uid) == (1, 1)
