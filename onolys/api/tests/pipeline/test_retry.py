"""One capped retry path, `POST /sessions/{id}/retry`,
re-enters whichever step failed. One repo transaction counts the retry and moves the state.

Runs against the isolated local Firestore emulator.
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers.auth import emulator_token
from helpers.document_builders import create_running_run, publish_fixture_report
from starlette.testclient import TestClient
from tasks.test_worker import SID, UID, runner_with
from tasks.test_worker import repo as worker_repo  # noqa: F401  (fixture)

from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.pipeline.presets import PresetResolver
from onolys_api.pipeline.start import retry_session
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import RunDoc
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import SessionError
from onolys_api.sessions.state import TRANSITIONS, advance
from onolys_api.tasks.errors import RetryableError, kind_for_code
from onolys_api.tasks.handlers import task_name
from onolys_api.usage import limits as caps
from onolys_api.utils import constants, paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import MAX_SESSION_RETRIES
from onolys_api.utils.paths import original_key, staging_key
from pipeline.test_first_run import (
    RecordingQueue,
    charge_session,
    make_client,
    mk_settings,
    new_session,
    rate,
    repo,  # noqa: F401  (fixture)
    user_counters,
)
from pipeline.test_start_run import READY

pytestmark = pytest.mark.unit
TRANSIENT = "upstream_unavailable"


def _uid() -> str:
    return f"u{uuid.uuid4().hex[:10]}"


def _hdr(uid: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + emulator_token(uid)}


def failed(repo, uid, *, step="transcribe", code=TRANSIENT, retry_count=0, ready=True, **fields):  # noqa: F811
    """A session that failed at `step` with `code`."""
    extra = dict(READY) if ready else {}
    sid = new_session(repo, uid, state="failed", ready=ready, **extra)
    sessions_docs.update_session(repo,
        uid, sid,
        {"error": {"code": code, "step": step, "kind": kind_for_code(code)}, "retry_count": retry_count,
         "step": step, **fields},
        status={"error_code": code},
    )  # fmt: skip
    return sid


def refail(repo, uid, sid, step="transcribe"):  # noqa: F811
    advance(
        repo, uid, sid, to="failed", step=step,
        error=SessionError(code=TRANSIENT, step=step, kind="transient"),
    )  # fmt: skip


def retry(app, uid, sid):
    with TestClient(app) as c:
        return c.post(f"/v1/sessions/{sid}/retry", headers=_hdr(uid))


def code_of(r) -> str:
    return r.json()["details"][0]["code"]


def mk(repo, queue=None, **kw):  # noqa: F811
    return make_client(repo, mk_settings(**kw), queue or RecordingQueue())


# ---- transitions, config, queue names ----


def test_failed_may_re_enter_validating_and_transcribing():
    assert {"validating", "transcribing", "running", "deleting"} <= TRANSITIONS["failed"]


def test_one_source_for_the_retry_cap():
    assert not hasattr(Settings(), "max_session_retries")
    assert MAX_SESSION_RETRIES == 3


def test_retry_tasks_get_their_own_queue_names():
    """Cloud Tasks drops a task whose name it has seen: a retry must not reuse the old one."""

    def p(kind, **kw):
        return TaskPayload(kind=kind, uid="u", sid="s1", **kw)

    assert task_name(p("validate")) == "s1-validate"
    assert task_name(p("validate", retry=1)) != task_name(p("validate"))
    assert task_name(p("transcribe", retry=2)) not in (task_name(p("transcribe")),
                                                         task_name(p("transcribe", retry=1)))
    poll = {"n": 1, "key": "poll-1"}
    assert task_name(p("transcribe", retry=1, **poll)) != task_name(p("transcribe", **poll))


# ---- the cap ----


def test_three_retries_succeed_and_the_fourth_is_409(repo):  # noqa: F811
    uid = _uid()
    queue = RecordingQueue()
    app = mk(repo, queue)
    sid = failed(repo, uid)
    for n in (1, 2, 3):
        r = retry(app, uid, sid)
        assert r.status_code == 202, r.text
        assert sessions_docs.get_session(repo, uid, sid).retry_count == n
        assert sessions_docs.get_session(repo, uid, sid).state == "transcribing"
        refail(repo, uid, sid)
    r = retry(app, uid, sid)
    assert r.status_code == 409 and code_of(r) == "invalid_state", r.text
    assert sessions_docs.get_session(repo, uid, sid).retry_count == 3
    assert sessions_docs.get_session(repo, uid, sid).state == "failed"
    assert [c.retry for c in queue.calls] == [1, 2, 3]


def test_status_retries_left_follows_the_same_cap(repo):  # noqa: F811
    uid = _uid()
    app = mk(repo)
    sid = failed(repo, uid)
    assert retry(app, uid, sid).status_code == 202
    refail(repo, uid, sid)
    st = sessions_docs.get_status(repo, uid, sid)
    assert (st.error_kind, st.retries_left) == ("transient", MAX_SESSION_RETRIES - 1)


def test_route_and_status_cannot_disagree_on_the_cap(repo, monkeypatch):  # noqa: F811
    monkeypatch.setattr(constants, "MAX_SESSION_RETRIES", 1)
    uid = _uid()
    app = mk(repo)
    sid = failed(repo, uid)
    assert retry(app, uid, sid).status_code == 202
    refail(repo, uid, sid)
    assert sessions_docs.get_status(repo, uid, sid).retries_left == 0
    assert retry(app, uid, sid).status_code == 409
    assert sessions_docs.get_session(repo, uid, sid).retry_count == 1


def test_two_concurrent_retries_at_count_2_one_winner(repo):  # noqa: F811
    queue = RecordingQueue()
    app = mk(repo, queue)
    uid = _uid()
    sid = failed(repo, uid, retry_count=2)
    headers = _hdr(uid)  # provision Auth once before racing the retry transaction
    barrier = threading.Barrier(2)

    def go():
        with TestClient(app) as c:
            barrier.wait()
            return c.post(f"/v1/sessions/{sid}/retry", headers=headers)

    with ThreadPoolExecutor(2) as ex:
        rs = [f.result() for f in [ex.submit(go) for _ in range(2)]]
    assert sorted(r.status_code for r in rs) == [202, 409], [r.text for r in rs]
    assert sessions_docs.get_session(repo, uid, sid).retry_count == 3
    assert len(queue.calls) == 1


# ---- refusals ----


@pytest.mark.parametrize("code", ["internal_error", "output_invalid", "no_speech",
                                  "audio_unreadable", "transcription_failed", "who_knows"])
def test_non_transient_failure_is_409_and_counts_nothing(repo, code):  # noqa: F811
    uid = _uid()
    queue = RecordingQueue()
    sid = failed(repo, uid, code=code)
    r = retry(mk(repo, queue), uid, sid)
    assert r.status_code == 409 and code_of(r) == "invalid_state", r.text
    assert sessions_docs.get_session(repo, uid, sid).retry_count == 0 and not queue.calls


@pytest.mark.parametrize("state", ["awaiting_input", "running", "transcribing", "created"])
def test_not_failed_is_409(repo, state):  # noqa: F811
    uid = _uid()
    sid = new_session(repo, uid, state=state, ready=True, **READY)
    r = retry(mk(repo), uid, sid)
    assert r.status_code == 409 and code_of(r) == "invalid_state", r.text
    assert sessions_docs.get_session(repo, uid, sid).retry_count == 0


def test_finalized_rating_is_409(repo):  # noqa: F811
    uid = _uid()
    sid = new_session(repo, uid, state="awaiting_input", ready=True, **READY)
    create_running_run(repo, uid, sid, "r1")
    assert publish_fixture_report(repo, uid, sid, "r1", {}) is not None
    sessions_docs.update_session(
        repo, uid, sid,
        {"state": "failed", "error": {"code": TRANSIENT, "step": "run", "kind": "transient"}},
        status={"state": "failed", "error_code": TRANSIENT},
    )
    r = retry(mk(repo), uid, sid)
    assert r.status_code == 409 and code_of(r) == "invalid_state", r.text
    assert sessions_docs.get_session(repo, uid, sid).retry_count == 0


def test_unknown_step_is_409(repo):  # noqa: F811
    uid = _uid()
    sid = failed(repo, uid, step="mystery")
    assert retry(mk(repo), uid, sid).status_code == 409


def test_another_users_session_is_404(repo):  # noqa: F811
    sid = failed(repo, _uid())
    assert retry(mk(repo), _uid(), sid).status_code == 404


# ---- each step re-enters the right state and enqueues the right task ----


def test_transcribe_resets_the_step_and_enqueues_transcribe(repo):  # noqa: F811
    uid = _uid()
    queue = RecordingQueue()
    sid = failed(repo, uid, steps={"transcribe": {
        "status": "failed", "attempts": 2, "error": TRANSIENT,
        "stt_operation": "op/1", "stt_start_owner": "o1",
        "stt_start_until": "2026-11-24T00:00:00+00:00",
    }})  # fmt: skip
    r = retry(mk(repo, queue), uid, sid)
    assert r.status_code == 202, r.text
    assert r.json()["session"] == {"id": sid, "status": "transcribing"}
    s = sessions_docs.get_session(repo, uid, sid)
    st = sessions_docs.get_status(repo, uid, sid)
    assert (s.state, s.retry_count, s.error) == ("transcribing", 1, None)
    rec = s.steps["transcribe"]
    assert (rec.status, rec.attempts, rec.stt_operation, rec.error) == ("pending", 0, None, None)
    assert (rec.stt_start_owner, rec.stt_start_until) == (None, None)
    assert (st.state, st.error_code, st.error_kind) == ("transcribing", None, None)
    assert [(c.kind, c.sid, c.retry) for c in queue.calls] == [("transcribe", sid, 1)]


def _validate_session(repo, uid, *, staged=True, **kw):  # noqa: F811
    sid = failed(repo, uid, step="validate", ready=False, upload={
        "upload_id": "up1", "format": "mp3", "content_type": "audio/mpeg", "size_bytes": 3,
    }, steps={"validate": {"status": "failed", "attempts": 2, "error": TRANSIENT}}, **kw)  # fmt: skip
    if staged:
        repo.blobs.put_bytes(staging_key(uid, sid, "up1"), b"abc")
    return sid


def test_validate_re_enters_validating_and_enqueues_validate(repo):  # noqa: F811
    uid = _uid()
    queue = RecordingQueue()
    sid = _validate_session(repo, uid)
    r = retry(mk(repo, queue), uid, sid)
    assert r.status_code == 202, r.text
    assert r.json()["session"]["status"] == "validating"
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.state, s.retry_count, s.error) == ("validating", 1, None)
    assert (s.steps["validate"].status, s.steps["validate"].attempts) == ("pending", 0)
    assert [(c.kind, c.retry) for c in queue.calls] == [("validate", 1)]


def test_validate_with_the_staged_copy_gone_is_409_and_counts_nothing(repo):  # noqa: F811
    uid = _uid()
    queue = RecordingQueue()
    sid = _validate_session(repo, uid, staged=False)
    r = retry(mk(repo, queue), uid, sid)
    assert r.status_code == 409 and code_of(r) == "invalid_state", r.text
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.state, s.retry_count) == ("failed", 0) and not queue.calls


def test_run_re_enters_running_with_the_same_submission(repo):  # noqa: F811

    uid = _uid()
    queue = RecordingQueue()
    sid = failed(repo, uid, step="run")
    rid = rate(repo, uid, sid)
    prior = RunDoc(change_goal="", clinician_speaker="S1", language="en",
                   transcript_sha256=sessions_docs.get_transcript(repo, uid, sid, "current").sha256,
                   uid=uid, session_id=sid, run_id="old", preset="p-old", n_runs=2,
                   status="failed", coded_span={"start_ms": 1000, "end_ms": 5000},
                   rating_id=rid, released=True)  # fmt: skip
    run_docs.create_run(repo, uid, sid, "old", prior)
    r = retry(mk(repo, queue), uid, sid)
    assert r.status_code == 202, r.text
    new_id = r.json()["run_id"]
    assert new_id != "old" and r.json()["session"] == {"id": sid, "status": "running"}
    run = run_docs.get_run(repo, uid, sid, new_id)
    assert (run.preset, run.n_runs, run.rating_id) == ("p-old", 2, rid)
    assert run.coded_span is not None and run.coded_span.start_ms == 1000
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.state, s.retry_count, s.error) == ("running", 1, None)
    assert [(c.kind, c.run_id) for c in queue.calls] == [("run", new_id)]
    assert user_counters(repo, uid) == (1, 2)  # a slot, and the run's 2 units charged (no held charge)
    assert s.charge.model_dump() == {"month": caps.utc_month(), "units": 2, "state": "held"}
    st = sessions_docs.get_status(repo, uid, sid)
    assert (st.state, st.error_code, st.error_kind, st.retries_left) == ("running", None, None, 0)


def test_run_retry_enqueue_failure_gives_the_slot_back_and_fails_again(repo):  # noqa: F811
    uid = _uid()
    sid = failed(repo, uid, step="run")
    r = retry(mk(repo, RecordingQueue(fail=True)), uid, sid)
    assert r.status_code == 503, r.text
    assert sessions_docs.get_session(repo, uid, sid).state == "failed"
    assert user_counters(repo, uid) == (0, 0)


def test_transcribe_retry_enqueue_failure_fails_the_session_again(repo):  # noqa: F811
    uid = _uid()
    sid = failed(repo, uid)
    r = retry(mk(repo, RecordingQueue(fail=True)), uid, sid)
    assert r.status_code == 503, r.text
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.state, s.error.code, s.error.kind, s.retry_count) == (
        "failed", TRANSIENT, "transient", 1
    )


# ---- POST /runs on a failed session ----


@pytest.mark.parametrize("code", [TRANSIENT, "internal_error", "no_speech"])
def test_post_runs_on_a_failed_session_is_409(repo, code):  # noqa: F811
    uid = _uid()
    queue = RecordingQueue()
    sid = failed(repo, uid, step="run", code=code)
    with TestClient(mk(repo, queue)) as c:
        r = c.post(f"/v1/sessions/{sid}/runs", json={}, headers=_hdr(uid))
    assert r.status_code == 409 and code_of(r) == "invalid_state", r.text
    assert run_docs.list_runs(repo, uid, sid) == [] and not queue.calls
    assert sessions_docs.get_session(repo, uid, sid).retry_count == 0


# ---- the silent worker retry never touches the counter ----


def test_silent_worker_retry_does_not_touch_retry_count(worker_repo):  # noqa: F811
    def boom(ctx):
        raise RetryableError("upstream_unavailable")

    p = TaskPayload(kind="validate", uid=UID, sid=SID)
    runner_with(worker_repo, boom).handle(p, retry_count=0)
    runner_with(worker_repo, boom).handle(p, retry_count=1)
    assert sessions_docs.get_session(worker_repo, UID, SID).retry_count == 0


@pytest.mark.parametrize("upload_metadata", [False, True])
def test_validate_retry_uses_existing_original_after_staging_is_gone(repo, upload_metadata):  # noqa: F811
    uid, queue, settings = _uid(), RecordingQueue(), mk_settings()
    sid = _validate_session(repo, uid, staged=False)
    if not upload_metadata:
        sessions_docs.update_session(repo, uid, sid, {"upload": None})
    repo.blobs.put_bytes(original_key(uid, sid, "mp3"), b"original")
    assert retry_session(
        repo, repo.blobs, queue, settings, PresetResolver(settings), uid, sid, "direct-retry",
    ) == ("validating", None)
    session = sessions_docs.get_session(repo, uid, sid)
    assert session.state == "validating" and session.retry_count == 1
    assert [(task.kind, task.retry, task.request_id) for task in queue.calls] == [
        ("validate", 1, "direct-retry"),
    ]


# ---- monthly charge on retry ----


def _refunded(repo, uid, sid, step):  # noqa: F811
    """A session that held a charge and was refunded when it failed at `step`."""
    charge_session(repo, uid, sid)
    sessions_docs.update_session(repo, uid, sid, {"state": "running" if step == "run" else "transcribing"})
    refail(repo, uid, sid, step=step)  # the failure hook refunds the held charge
    sessions_docs.update_session(repo, uid, sid, {"retry_count": 0})
    assert sessions_docs.get_session(repo, uid, sid).charge.state == "refunded"
    assert user_counters(repo, uid) == (0, 0)


def _fill_month(repo, uid):  # noqa: F811
    repo.client.document(paths.usage_month(uid, caps.utc_month())).set(
        {"uid": uid, "month": caps.utc_month(), "runs": 10}
    )


@pytest.mark.parametrize("step", ["transcribe", "run"])
def test_refunded_session_is_charged_again_on_retry(repo, step):  # noqa: F811
    uid = _uid()
    sid = failed(repo, uid, step=step)
    _refunded(repo, uid, sid, step)
    r = retry(mk(repo, RecordingQueue()), uid, sid)
    assert r.status_code == 202, r.text
    s = sessions_docs.get_session(repo, uid, sid)
    assert s.charge.model_dump() == {"month": caps.utc_month(), "units": 1, "state": "held"}
    assert s.retry_count == 1
    assert user_counters(repo, uid)[1] == 1


@pytest.mark.parametrize("step", ["transcribe", "run"])
def test_retry_at_the_monthly_cap_is_429_and_not_counted(repo, step):  # noqa: F811
    uid = _uid()
    sid = failed(repo, uid, step=step)
    _refunded(repo, uid, sid, step)
    _fill_month(repo, uid)
    queue = RecordingQueue()
    r = retry(mk(repo, queue), uid, sid)
    assert r.status_code == 429 and code_of(r) == "monthly_cap_reached", r.text
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.state, s.retry_count, s.charge.state) == ("failed", 0, "refunded")
    assert user_counters(repo, uid) == (0, 10) and not queue.calls


@pytest.mark.parametrize("step", ["transcribe", "run"])
def test_retry_with_a_held_charge_does_not_charge_twice(repo, step):  # noqa: F811
    uid = _uid()
    sid = failed(repo, uid, step=step)
    charge_session(repo, uid, sid)  # a kept-unit failure: the charge stays held
    assert user_counters(repo, uid) == (0, 1)
    r = retry(mk(repo, RecordingQueue()), uid, sid)
    assert r.status_code == 202, r.text
    assert sessions_docs.get_session(repo, uid, sid).charge.state == "held"
    assert user_counters(repo, uid)[1] == 1


def test_run_retry_of_a_refunded_five_unit_run_charges_five(repo):  # noqa: F811
    uid = _uid()
    sid = failed(repo, uid, step="run")
    rid = rate(repo, uid, sid)
    sha = sessions_docs.get_transcript(repo, uid, sid, "current").sha256
    run_docs.create_run(repo, uid, sid, "old", RunDoc(
        change_goal="", clinician_speaker="S1", language="en", transcript_sha256=sha, uid=uid,
        session_id=sid, run_id="old", preset="p-old", n_runs=5, status="failed", rating_id=rid,
        released=True))  # fmt: skip
    _refunded(repo, uid, sid, "run")  # the session itself was a 1-unit submit
    r = retry(mk(repo, RecordingQueue()), uid, sid)
    assert r.status_code == 202, r.text
    s = sessions_docs.get_session(repo, uid, sid)
    assert s.charge.model_dump() == {"month": caps.utc_month(), "units": 5, "state": "held"}
    assert user_counters(repo, uid) == (1, 5)


# ---- a busy run retry queues (never 429 concurrent_runs) ----


def _busy_run_retry(repo, uid, queue, **kw):  # noqa: F811
    sid = failed(repo, uid, step="run")
    rate(repo, uid, sid)
    return sid, retry(mk(repo, queue, max_active_runs=0), uid, sid)


def test_busy_run_retry_queues_counts_once_and_charges_once(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    sid, r = _busy_run_retry(repo, uid, queue)
    assert r.status_code == 202, r.text
    assert r.json() == {"session": {"id": sid, "status": "queued"}, "run_id": None}
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.state, s.retry_count, s.error) == ("queued", 1, None)
    assert s.charge.model_dump() == {"month": caps.utc_month(), "units": 1, "state": "held"}
    assert run_docs.list_runs(repo, uid, sid) == [] and not queue.calls
    assert user_counters(repo, uid) == (0, 1)
    st = sessions_docs.get_status(repo, uid, sid)
    assert (st.state, st.error_code) == ("queued", None)


def test_busy_run_retry_with_a_refunded_charge_charges_once(repo):  # noqa: F811
    uid = _uid()
    sid = failed(repo, uid, step="run")
    rate(repo, uid, sid)
    _refunded(repo, uid, sid, "run")
    r = retry(mk(repo, RecordingQueue(), max_active_runs=0), uid, sid)
    assert r.status_code == 202 and r.json()["session"]["status"] == "queued", r.text
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.retry_count, s.charge.state) == (1, "held")
    assert user_counters(repo, uid) == (0, 1)


def test_queued_retry_starts_without_counting_or_charging_again(repo):  # noqa: F811
    from onolys_api.pipeline import reservations

    uid = _uid()
    sid = failed(repo, uid, step="run")
    rid = rate(repo, uid, sid)
    sha = sessions_docs.get_transcript(repo, uid, sid, "current").sha256
    run_docs.create_run(repo, uid, sid, "old", RunDoc(
        change_goal="", clinician_speaker="S1", language="en", transcript_sha256=sha, uid=uid,
        session_id=sid, run_id="old", preset="p-old", n_runs=2, status="failed", rating_id=rid,
        coded_span={"start_ms": 1000, "end_ms": 5000}, released=True))  # fmt: skip
    r = retry(mk(repo, RecordingQueue(), max_active_runs=0), uid, sid)
    assert r.json()["session"]["status"] == "queued", r.text
    assert user_counters(repo, uid) == (0, 2)
    out = reservations.start_run(
        repo, uid, sid, "new", 1, "sha-test", 5,
        reservations.StartPolicy(allowed_states=("queued",)),
    )
    assert out == "started"
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.state, s.retry_count, s.charge.units) == ("running", 1, 2)
    run = run_docs.get_run(repo, uid, sid, "new")
    assert (run.preset, run.n_runs) == ("p-old", 2)
    assert run.coded_span is not None and run.coded_span.start_ms == 1000
    assert user_counters(repo, uid) == (1, 2)


def test_busy_run_retry_at_the_monthly_cap_is_429_and_writes_nothing(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    sid = failed(repo, uid, step="run")
    rate(repo, uid, sid)
    _refunded(repo, uid, sid, "run")
    _fill_month(repo, uid)
    r = retry(mk(repo, queue, max_active_runs=0), uid, sid)
    assert r.status_code == 429 and code_of(r) == "monthly_cap_reached", r.text
    s = sessions_docs.get_session(repo, uid, sid)
    assert (s.state, s.retry_count, s.charge.state) == ("failed", 0, "refunded")
    assert user_counters(repo, uid) == (0, 10) and not queue.calls


def test_idle_run_retry_is_unchanged(repo):  # noqa: F811
    uid, queue = _uid(), RecordingQueue()
    sid = failed(repo, uid, step="run")
    rate(repo, uid, sid)
    r = retry(mk(repo, queue), uid, sid)
    assert r.status_code == 202 and r.json()["session"]["status"] == "running", r.text
    assert r.json()["run_id"]
