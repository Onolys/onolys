"""Clinician detection on the transcribe path: one write, run start after commit."""

from functools import partial

import pytest
from helpers.document_builders import create_running_run, seed, take_slot
from helpers.transcription import SID, UID, CountingLLM, Env, fixture_stt
from helpers.transcription import make_env as make_env
from onolys_engine import LLMBadOutput, LLMUnavailable, Transcript, TranscriptTurn

from onolys_api.external.firestore.store import in_transaction
from onolys_api.pipeline.start import maybe_start_first_run
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.lifecycle import cancel_session
from onolys_api.sessions.state import advance
from onolys_api.usage import limits as caps
from onolys_api.usage.charge import charge_in_transaction, read_charge_usage
from onolys_api.usage.limits import LimitDefaults
from onolys_api.utils import paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import TRANSCRIPT_ID

pytestmark = pytest.mark.unit


def _ready_for_run(env: Env) -> None:
    """A rating is submitted, so a detected session can start its first run."""
    sessions_docs.update_session(env.db, UID, SID, {"rating_submitted": True})


def _real_hook(env: Env, max_active: int = 1) -> None:
    settings = Settings(env="test", adapters="stub", max_active_runs=max_active)
    env.start_hook = partial(maybe_start_first_run, settings=settings)


def _charge(env: Env) -> None:
    ref = env.db.client.document(paths.session(SID))
    user_ref = env.db.client.document(paths.document("users", UID))
    month = caps.utc_month()
    defaults = LimitDefaults(eval_month=10, interview_month=5)

    def fn(txn):
        sess = ref.get(transaction=txn).to_dict() or {}
        user = user_ref.get(transaction=txn).to_dict() or {}
        usage_ref, usage = read_charge_usage(env.db, txn, UID, month)
        return charge_in_transaction(txn, ref, sess, usage_ref, usage, user, UID, month, 1, defaults)

    assert in_transaction(env.db, fn) is True


def test_unlabelled_transcript_is_detected_and_written_once(make_env):
    writes: list[dict] = []

    def spy(*a, **kw):
        writes.append(kw)
        return advance(*a, **kw)

    env = make_env(advance_hook=spy)
    env.start()
    env.run_polls()
    s = env.session
    assert env.llm.calls == 1
    assert (s.state, s.transcript_ready, s.clinician_speaker) == ("awaiting_input", True, "S1")
    detection = (env.db.client.document(paths.session(SID)).get().to_dict())["clinician_detection"]
    assert detection["speaker"] == "S1" and detection["model"] and "metrics" in detection
    assert len(writes) == 1 and writes[0]["to"] == "awaiting_input"
    assert writes[0]["only_from"] == ("transcribing",)
    assert set(writes[0]["extra_fields"]) == {"clinician_speaker", "clinician_detection"}
    assert env.hook_calls == [(UID, SID)]


def test_run_starts_after_the_write(make_env):
    env = make_env()
    _real_hook(env)
    _ready_for_run(env)
    env.start()
    env.run_polls()
    assert env.session.state == "running"
    assert env.llm.calls == 1


def test_run_queues_when_a_slot_is_busy(make_env):
    env = make_env()
    _real_hook(env, max_active=1)
    _ready_for_run(env)
    seed(env.db, UID, "s-busy")  # another session of the user holds the only run slot
    create_running_run(env.db, UID, "s-busy", "r1")
    take_slot(env.db, UID)
    env.start()
    env.run_polls()
    assert env.session.state == "queued"
    assert env.session.clinician_speaker == "S1"


def test_fully_roled_transcript_makes_no_llm_call(blobs, *, db_factory, monkeypatch):
    roled = Transcript(turns=[
        TranscriptTurn(id=f"t{i}", speaker=f"S{i % 2 + 1}", text="word " * 40,
                       role="clinician" if i % 2 == 0 else "client")
        for i in range(4)
    ])
    stt = fixture_stt(blobs, {"A": 60, "B": 60})
    env = Env(blobs, stt, db_factory=db_factory)
    monkeypatch.setattr(
        "onolys_api.transcription.transcribe.check_transcript", lambda t: None
    )
    real_poll = stt.poll

    async def poll(handle):
        done = await real_poll(handle)
        return done.model_copy(update={"transcript": roled}) if done else done

    stt.poll = poll
    env.start()
    env.run_polls()
    assert env.llm.calls == 0
    assert (env.session.state, env.session.clinician_speaker) == ("awaiting_input", "S1")
    doc = env.db.client.document(paths.session(SID)).get().to_dict()
    assert doc.get("clinician_detection") is None


@pytest.mark.parametrize("state", ["awaiting_input", "queued", "running"])
def test_redelivery_after_the_write_makes_no_llm_call(make_env, state):
    env = make_env()
    env.start()
    p = env.queue.pending[0]
    env.run_polls()
    assert env.llm.calls == 1 and len(env.hook_calls) == 1
    sessions_docs.update_session(env.db, UID, SID, {"state": state})
    sessions_docs.update_session(env.db, UID, SID, {"steps.transcribe.status": "pending"})
    env.poll(p.n)
    assert env.llm.calls == 1
    assert len(env.hook_calls) == 2  # one hook per delivery that finds the session past the write


def test_transient_failure_retries_then_fails_upstream_unavailable(make_env):
    env = make_env(llm=CountingLLM(fail=LLMUnavailable("x")))
    env.start()
    p = env.queue.pending.pop(0)
    first = env.runner.handle(p, 0)
    assert (first.status_code, first.outcome) == (503, "retry")
    assert env.session.state == "transcribing"
    assert env.runner.handle(p, 1).outcome == "failed"
    assert env.session.error.code == "upstream_unavailable"
    assert env.llm.calls == 2


def test_bad_output_fails_clinician_detection_failed_and_refunds(make_env):
    env = make_env(llm=CountingLLM(fail=LLMBadOutput("x")))
    _charge(env)
    env.start()
    env.run_polls()
    s = env.session
    assert (s.state, s.error.code) == ("failed", "clinician_detection_failed")
    assert s.charge.state == "refunded" and s.error.counted is False
    assert env.llm.calls == 1
    with pytest.raises(Exception):  # noqa: B017 - no transcript was stored
        sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID)
    assert env.hook_calls == []


def test_cancel_during_detection_stays_cancelled(make_env):
    holder: dict = {}

    def cancel():
        cancel_session(holder["env"].db, UID, SID)

    env = make_env(llm=CountingLLM(on_call=cancel))
    holder["env"] = env
    env.start()
    env.run_polls()
    assert env.session.state == "cancelled"
    assert env.hook_calls == []
    with pytest.raises(Exception):  # noqa: B017 - no transcript was stored
        sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID)


def test_concurrent_delivery_that_loses_the_write_finishes_like_a_redelivery(make_env):
    """Two polls of one job both reach the write: the loser finds `awaiting_input` (409) and
    must finish and start the run, not fail the step with internal_error."""

    def lose_race(*a, **kw):
        advance(*a, **kw)  # the other delivery commits first
        return advance(*a, **kw)  # this one is rejected by only_from

    env = make_env(advance_hook=lose_race)
    env.start()
    env.run_polls()
    s = env.session
    assert s.state == "awaiting_input" and s.error is None
    assert s.steps["transcribe"].status == "done"
    assert env.hook_calls == [(UID, SID)]
