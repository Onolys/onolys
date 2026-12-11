"""Transcript, clinician detection and scoring handoffs run as separate named tasks."""

import logging
from datetime import timedelta

import pytest
from helpers.transcription import SID, UID, CountingLLM, Env, fixture_stt
from helpers.transcription import make_env as make_env
from helpers.upload_requests import _lines
from onolys_engine import Engine, LLMBadOutput, LLMUnavailable, Transcript, TranscriptTurn

from onolys_api.external.firestore.store import in_transaction
from onolys_api.runs.docs import list_runs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.lifecycle import cancel_session
from onolys_api.sessions.sweep import settle_if_stale
from onolys_api.tasks.errors import RetryableError
from onolys_api.transcription import transcribe as stt_worker
from onolys_api.usage.allowance import Usage
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import TRANSCRIPT_ID
from onolys_api.utils.error_codes import ErrorCode

pytestmark = pytest.mark.unit


def _charge(env: Env) -> None:
    ref = env.db.client.document(paths.session(SID))
    defaults = LimitDefaults(eval_month=10, interview_month=5)

    def fn(txn):
        usage = Usage.session(env.db, txn, UID, ref, ref.get(transaction=txn).to_dict() or {})
        return usage.charge(1, defaults=defaults)

    assert in_transaction(env.db, fn) is True


def _transcribe(env: Env):
    env.start()
    env.run_polls()
    (task,) = env.detection_tasks
    return task


def test_transcript_and_detection_tasks_handoff_without_delay(make_env):
    env = make_env()
    detector = _transcribe(env)
    session = env.session
    assert (session.state, session.transcript_ready, session.clinician_speaker) == (
        "detecting", True, None,
    )
    assert session.steps["transcribe"].status == "done"
    assert env.llm.calls == 0
    assert env.runner.handle(detector).outcome == "done"
    assert env.runner.handle(detector, 1).outcome == "duplicate"
    session = env.session
    assert session.state == "running"
    assert session.clinician_speaker == "S1" and env.llm.calls == 1
    assert session.clinician_detection["speaker"] == "S1"
    assert session.clinician_detection["metrics"]["calls"] == 1
    (run,) = list_runs(env.db, UID, SID)
    (task,) = [p for p in env.queue.pending if p.kind == "run"]
    assert session.first_run_id == run.run_id == task.run_id
    assert (f"{SID}-detect-clinician", 0) in env.queue.delays
    assert (f"{run.run_id}-run", 0) in env.queue.delays


@pytest.fixture
def roled_stt(blobs, monkeypatch):
    roled = Transcript(turns=[
        TranscriptTurn(id=f"t{i}", speaker=f"S{i % 2 + 1}", text="word " * 40,
                       role="clinician" if i % 2 == 0 else "client")
        for i in range(4)
    ])
    stt = fixture_stt(blobs, {"A": 60, "B": 60})
    real_poll = stt.poll

    async def poll(handle):
        done = await real_poll(handle)
        return done.model_copy(update={"transcript": roled}) if done else done

    monkeypatch.setattr(stt, "poll", poll)
    return stt


@pytest.mark.parametrize("detection_configured", [False, True])
def test_fully_roled_transcript_queues_scoring_directly(
    blobs, monkeypatch, roled_stt, detection_configured, *, db_factory,
):
    if not detection_configured:
        monkeypatch.setattr(Engine, "should_detect_clinician", lambda self, clinician: False)
    env = Env(blobs, roled_stt, db_factory=db_factory)
    assert env.start().outcome == "done"
    env.run_polls()
    assert env.llm.calls == 0 and not env.detection_tasks
    assert (env.session.state, env.session.clinician_speaker) == ("running", "S1")
    assert env.session.clinician_detection is None
    (scoring,) = [p for p in env.queue.pending if p.kind == "run"]
    assert scoring.run_id == env.session.first_run_id


def test_direct_scoring_handoff_retries_without_reserving_twice(
    blobs, monkeypatch, roled_stt, *, db_factory,
):
    env = Env(blobs, roled_stt, db_factory=db_factory)
    enqueue = env.queue.enqueue

    def fail_scoring(payload, delay_s=0.0):
        if payload.kind == "run":
            raise RuntimeError("queue unavailable")
        enqueue(payload, delay_s)

    monkeypatch.setattr(env.queue, "enqueue", fail_scoring)
    assert env.start().outcome == "done"
    assert env.poll(1).outcome == "retry"
    assert env.session.state == "running" and not env.detection_tasks
    run_id = env.session.first_run_id
    monkeypatch.setattr(env.queue, "enqueue", enqueue)
    assert env.poll(1, 1).outcome == "done"
    (scoring,) = [task for task in env.queue.pending if task.kind == "run"]
    (run,) = list_runs(env.db, UID, SID)
    assert scoring.run_id == run.run_id == run_id
    assert env.llm.calls == 0


def test_interrupted_direct_handoff_keeps_the_published_phase_after_policy_changes(
    blobs, monkeypatch, roled_stt, *, db_factory,
):
    env = Env(blobs, roled_stt, db_factory=db_factory)
    dispatch = stt_worker.dispatch_first_run

    def interrupt_dispatch(*args, **kwargs):
        raise RetryableError(ErrorCode.UPSTREAM_UNAVAILABLE)

    monkeypatch.setattr(stt_worker, "dispatch_first_run", interrupt_dispatch)
    assert env.start().outcome == "done"
    assert env.poll(1).outcome == "retry"
    assert env.session.state == "transcribing" and env.session.transcript_ready
    assert not list_runs(env.db, UID, SID)

    monkeypatch.setattr(stt_worker, "dispatch_first_run", dispatch)
    monkeypatch.setattr(Engine, "should_detect_clinician", lambda self, clinician: True)
    assert env.poll(1, 1).outcome == "done"
    assert env.session.state == "running" and env.llm.calls == 0
    assert not env.detection_tasks
    (scoring,) = [task for task in env.queue.pending if task.kind == "run"]
    assert scoring.run_id == env.session.first_run_id


def test_omitted_detection_with_unknown_roles_fails_without_a_followup(make_env, monkeypatch):
    monkeypatch.setattr(Engine, "should_detect_clinician", lambda self, clinician: False)
    env = make_env()
    _charge(env)
    assert env.start().outcome == "done"
    assert env.poll(1).outcome == "failed"
    assert env.session.error.code == ErrorCode.CLINICIAN_DETECTION_FAILED.code
    assert env.session.charge.state == "refunded"
    assert env.session.clinician_speaker is None and env.llm.calls == 0
    assert not env.detection_tasks and not list_runs(env.db, UID, SID)


def test_stale_detection_delivery_after_omission_makes_no_model_call(make_env, monkeypatch):
    env = make_env()
    task = _transcribe(env)
    monkeypatch.setattr(Engine, "should_detect_clinician", lambda self, clinician: False)
    assert env.runner.handle(task).outcome == "failed"
    assert env.session.error.code == ErrorCode.CLINICIAN_DETECTION_FAILED.code
    assert env.llm.calls == 0 and not list_runs(env.db, UID, SID)


def test_late_stt_failure_cannot_stop_detection(make_env, monkeypatch):
    env = make_env()
    env.start()
    check = stt_worker.check_transcript

    def stale_failure(transcript):
        monkeypatch.setattr(stt_worker, "check_transcript", check)
        assert env.poll(2).outcome == "done"
        return ErrorCode.TRANSCRIPTION_FAILED

    monkeypatch.setattr(stt_worker, "check_transcript", stale_failure)
    assert env.poll(1).outcome == "superseded"
    assert env.session.state == "detecting"
    assert env.session.steps["transcribe"].status == "done"
    assert len(env.detection_tasks) == 1


@pytest.mark.parametrize("detection_removed", [False, True])
def test_transcribe_replay_recovers_dispatch_without_republishing(
    make_env, monkeypatch, detection_removed,
):
    env = make_env()
    enqueue = env.queue.enqueue

    def fail_detection(payload, delay_s=0.0):
        if payload.kind == "detect-clinician":
            raise RuntimeError("queue unavailable")
        enqueue(payload, delay_s)

    monkeypatch.setattr(env.queue, "enqueue", fail_detection)
    env.start()
    assert env.poll(1).outcome == "retry"
    published = sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID)
    assert env.session.state == "detecting" and env.detection_tasks == []
    monkeypatch.setattr(env.queue, "enqueue", enqueue)
    if detection_removed:
        monkeypatch.setattr(Engine, "should_detect_clinician", lambda self, clinician: False)
    assert env.poll(1, 1).outcome == "done"
    (task,) = env.detection_tasks
    assert sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID) == published
    if detection_removed:
        assert env.runner.handle(task).outcome == "failed"
        assert env.session.error.code == ErrorCode.CLINICIAN_DETECTION_FAILED.code
        assert env.llm.calls == 0 and not list_runs(env.db, UID, SID)


def test_detection_replay_recovers_run_dispatch_with_existing_live_claim(make_env, monkeypatch):
    env = make_env()
    detector = _transcribe(env)
    enqueue = env.queue.enqueue

    def interrupt_enqueue(payload, delay_s=0.0):
        if payload.kind == "run":
            raise KeyboardInterrupt
        enqueue(payload, delay_s)

    monkeypatch.setattr(env.queue, "enqueue", interrupt_enqueue)
    with pytest.raises(KeyboardInterrupt):
        env.runner.handle(detector)
    session = env.session
    assert session.state == "running" and session.steps["detect-clinician"].status == "running"
    run_id = session.first_run_id
    monkeypatch.setattr(env.queue, "enqueue", enqueue)
    assert env.runner.handle(detector, 1).outcome == "done"
    (run_task,) = [p for p in env.queue.pending if p.kind == "run"]
    assert run_task.run_id == run_id and env.llm.calls == 1
    assert len(list_runs(env.db, UID, SID)) == 1


def test_overlapping_dispatch_success_wins_over_enqueue_failure(make_env, monkeypatch):
    env = make_env()
    detector = _transcribe(env)
    enqueue = env.queue.enqueue
    replays = []

    def overlap(payload, delay_s=0.0):
        if payload.kind == "run" and not replays:
            replays.append(payload)
            replay = env.runner.handle(detector, 1)
            assert replay.outcome == "done"
            raise RuntimeError("ambiguous queue response")
        enqueue(payload, delay_s)

    monkeypatch.setattr(env.queue, "enqueue", overlap)
    assert env.runner.handle(detector).outcome == "superseded"
    assert env.session.state == "running"
    assert env.session.steps["detect-clinician"].status == "done"
    assert env.llm.calls == 1 and len(list_runs(env.db, UID, SID)) == 1


def test_enqueue_retry_preserves_detection_claim_for_successful_delivery(make_env, monkeypatch):
    env = make_env()
    detector = _transcribe(env)
    enqueue = env.queue.enqueue

    def fail(payload, delay_s=0.0):
        if payload.kind == "run":
            raise RuntimeError("queue unavailable")
        enqueue(payload, delay_s)

    monkeypatch.setattr(env.queue, "enqueue", fail)
    assert env.runner.handle(detector).outcome == "retry"
    assert env.session.state == "running"
    assert env.session.steps["detect-clinician"].status == "running"
    monkeypatch.setattr(env.queue, "enqueue", enqueue)
    assert env.runner.handle(detector, 1).outcome == "done"
    assert env.session.steps["detect-clinician"].attempts == 1
    assert env.llm.calls == 1 and len(list_runs(env.db, UID, SID)) == 1


def test_transient_failure_retries_then_fails_upstream_unavailable(make_env):
    env = make_env(llm=CountingLLM(fail=LLMUnavailable("x")))
    task = _transcribe(env)
    first = env.runner.handle(task)
    assert (first.status_code, first.outcome) == (503, "retry")
    assert env.session.state == "detecting"
    assert env.runner.handle(task, 1).outcome == "failed"
    assert env.session.error.code == "upstream_unavailable"
    assert env.llm.calls == 2


@pytest.mark.parametrize("polling", [False, True])
def test_old_transcription_without_final_goal_refunds_before_provider_call(
    make_env, monkeypatch, polling,
):
    env = make_env()
    _charge(env)
    if polling:
        assert env.start().outcome == "done"
    sessions_docs.update_session(env.db, UID, SID, {"rating_submitted": False, "change_goal": None})

    async def unexpected_poll(*args):
        pytest.fail("Transcription polled the provider without a final goal")

    monkeypatch.setattr(env.stt, "poll", unexpected_poll)
    result = env.poll(1) if polling else env.start()
    assert result.outcome == "failed"
    assert env.stt.submits == int(polling)
    session = env.session
    assert (session.state, session.error.step, session.error.code) == (
        "failed", "transcribe", "internal_error",
    )
    assert session.charge.state == "refunded"
    assert not env.detection_tasks


def test_missing_goal_fails_and_refunds_before_calling_model(make_env):
    env = make_env()
    _charge(env)
    task = _transcribe(env)
    sessions_docs.update_session(env.db, UID, SID, {"rating_submitted": False, "change_goal": None})
    assert env.runner.handle(task).outcome == "failed"
    assert env.session.state == "failed" and env.session.error.code == "internal_error"
    assert env.session.charge.state == "refunded"
    assert env.llm.calls == 0 and not list_runs(env.db, UID, SID)


def test_lost_detection_task_is_swept_and_refunds(make_env):
    env = make_env()
    _charge(env)
    _transcribe(env)
    session = env.session
    settled = settle_if_stale(
        env.db, session, session.stage_started_at + timedelta(hours=1), Settings(env="test")
    )
    assert (settled.state, settled.error.step) == ("failed", "detect-clinician")
    assert settled.error.code == "deadline_exceeded" and settled.charge.state == "refunded"


def test_bad_output_fails_clinician_detection_failed_and_refunds(make_env, caplog):
    env = make_env(llm=CountingLLM(fail=LLMBadOutput("x")))
    _charge(env)
    task = _transcribe(env)
    with caplog.at_level(logging.INFO):
        env.runner.handle(task)
    (alert,) = [
        d for d in _lines(caplog)
        if d.get("status") == "failed"
        and d.get("error_code") == ErrorCode.CLINICIAN_DETECTION_FAILED.code
    ]
    assert alert["step"] == "detect-clinician"
    session = env.session
    assert (session.state, session.error.code) == ("failed", "clinician_detection_failed")
    assert session.charge.state == "refunded" and session.error.counted is False
    assert session.transcript_ready and session.clinician_speaker is None
    assert env.llm.calls == 1 and not list_runs(env.db, UID, SID)


def test_cancel_during_detection_stays_cancelled(make_env):
    holder: dict = {}

    def cancel():
        cancel_session(holder["env"].db, UID, SID)

    env = make_env(llm=CountingLLM(on_call=cancel))
    holder["env"] = env
    assert env.runner.handle(_transcribe(env)).outcome == "cancelled"
    assert env.session.state == "cancelled"
    assert env.session.clinician_speaker is None and not list_runs(env.db, UID, SID)
