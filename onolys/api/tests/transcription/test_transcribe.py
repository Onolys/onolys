"""The `transcribe` step and its poll chain. Fake clock and queue, no sleeps."""

from datetime import timedelta

import pytest
from helpers.logging import render
from helpers.transcription import SID, T0, UID, Env, FlakyPollStt, RecQueue, fixture_stt
from helpers.transcription import make_env as make_env

from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.external.firestore.store import NotFoundError
from onolys_api.external.stt.providers import FixtureStt, uri_hash
from onolys_api.external.stt.types import Word
from onolys_api.runs.docs import list_runs
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import (
    RecordingDoc,
    transcript_sha256,
)
from onolys_api.tasks.handlers import task_name
from onolys_api.transcription import transcribe as tr
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import TRANSCRIPT_ID
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import AdapterError
from onolys_api.utils.paths import canonical_key

pytestmark = pytest.mark.unit


def test_start_stores_operation_and_enqueues_delayed_poll(make_env):
    env = make_env()
    assert env.start().status_code == 200
    s = env.session
    assert env.stt.submits == 1
    assert tr.operation_name(s.steps["transcribe"].stt_operation).startswith("fixture:")
    assert s.steps["transcribe"].status == "pending"  # released: a redelivery can resume
    assert s.state == "transcribing"
    assert env.queue.delays == [(f"{SID}-poll-1", 15)]
    assert env.detection_tasks == []


def test_start_passes_canonical_audio_and_session_params(blobs, *, db_factory):
    stt = FixtureStt()
    env = Env(blobs, stt, title="my title", db_factory=db_factory)
    env.start()
    audio, params = stt.started[0]
    assert audio.uri == blobs.uri(canonical_key(UID, SID))
    assert audio.mime == "audio/flac" and audio.duration_ms == 600_000
    assert (params.provider, params.model, params.language) == ("p", "m", "en")
    assert (params.diarization, params.speakers_min, params.speakers_max) == (True, 2, 2)
    assert params.options == {"stub_hint": "ok"}


def test_polls_until_ready_then_detecting(make_env, blobs, *, db_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=2), db_factory=db_factory)
    sessions_docs.update_session(env.db, UID, SID, {"coded_span": {"start_turn": 0, "end_turn": 2}})
    env.start()
    env.run_polls()
    # poll 3 queued poll 4 before it found the transcript; poll 4 then found the step done
    assert [entry for entry in env.queue.delays if "poll-" in entry[0]] == [
        (f"{SID}-poll-{n}", 15) for n in (1, 2, 3, 4)
    ]
    assert (f"{SID}-detect-clinician", 0) in env.queue.delays
    s = env.session
    assert (s.state, s.transcript_ready) == ("detecting", True)
    assert s.steps["transcribe"].status == "done" and s.error is None
    st = sessions_docs.get_status(env.db, UID, SID)
    assert (st.state, st.transcript_ready, st.progress) == ("detecting", True, 40)
    assert len(sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID).transcript.turns) == 2
    assert len(env.detection_tasks) == 1
    assert env.stt.submits == 1
    stored = sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID).transcript
    assert "stt_run" not in stored.model_dump()
    doc = sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID, resolve=False)
    assert doc.sha256 == transcript_sha256(stored)
    assert doc.language == (stored.language or s.language)
    assert s.stt.run.provider == "fixture"
    assert s.stt.run.adapter_version == "fixture-1"


@pytest.mark.parametrize(("span", "counts", "code"), [
    ({"start_ms": 500_000, "end_ms": 510_000}, {"A": 60, "B": 60}, "invalid_coded_span"),
    (None, {"A": 3_100, "B": 3_100}, "session_too_long"),
])
def test_invalid_coded_audio_skips_the_first_run(make_env, span, counts, code):
    env = make_env(counts)
    sessions_docs.update_session(env.db, UID, SID, {"coded_span": span})
    env.start()
    env.run_polls()

    session = env.session
    assert session.state == "failed"
    assert session.error.code == code
    assert not session.transcript_ready
    assert env.stt.submits == 1
    assert env.detection_tasks == []
    assert list_runs(env.db, UID, SID) == []


def test_three_speakers_reach_the_gate(make_env):
    env = make_env({"A": 100, "B": 60, "C": 20})  # smallest has 11%, second has 33%
    env.start()
    env.run_polls()
    s = env.session
    assert s.state == "detecting" and s.transcript_ready
    turns = sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID).transcript.turns
    assert {t.speaker for t in turns} == {"S1", "S2", "S3"}
    assert len(env.detection_tasks) == 1


def test_large_transcript_is_stored_as_a_pointer(make_env):
    env = make_env({"S": 60, "A": 60_000, "B": 60_000})
    sessions_docs.update_session(env.db, UID, SID, {"coded_span": {"start_turn": 0, "end_turn": 1}})
    env.start()
    env.run_polls()
    raw = sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID, resolve=False)
    assert raw.transcript is None and raw.pointer is not None
    assert raw.pointer.size_bytes > 500 * 1024
    resolved = sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID)
    assert raw.sha256 == transcript_sha256(resolved.transcript)
    assert raw.language == (resolved.transcript.language or env.session.language)
    assert env.session.state == "detecting"


# ---- exactly-once start ----


def test_redelivered_transcribe_resumes_and_never_resubmits(make_env):
    env = make_env()
    env.start()
    op = env.session.steps["transcribe"].stt_operation
    env.start(retry=1)  # redelivery after a crash past the stored handle: it polls instead
    assert env.stt.submits == 1
    assert env.session.steps["transcribe"].stt_operation == op
    assert env.queue.delays[0] == (f"{SID}-poll-1", 15)
    env.run_polls()
    assert env.session.state == "detecting" and env.stt.submits == 1


def test_start_after_done_requeues_only_the_named_detector(make_env):
    env = make_env()
    env.start()
    env.run_polls()
    assert env.start().status_code == 200
    assert env.stt.submits == 1 and len(env.detection_tasks) == 1


# ---- the submission lease ----


class FlakyStartStt(FixtureStt):
    """First `start` raises a retryable provider error."""

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.fail_next = True

    async def start(self, audio, params):
        if self.fail_next:
            self.fail_next = False
            raise AdapterError(ErrorCode.UPSTREAM_UNAVAILABLE)
        return await super().start(audio, params)


def test_failed_submit_is_retried_after_its_lease_not_at_once(blobs, *, db_factory):
    stt = FlakyStartStt()
    env = Env(blobs, stt, db_factory=db_factory)
    first = env.start(0)
    assert (first.status_code, first.outcome) == (503, "retry")
    again = env.start(1)  # the lease is still held: wait it out, do not submit a second time
    assert again.status_code == 200 and stt.submits == 0
    assert env.queue.delays[-1][1] == 120 and env.queue.delays[-1][0].startswith(f"{SID}-recover-")
    env.run_polls()
    assert env.session.state == "detecting" and stt.submits == 1


def test_a_dead_submitter_is_recovered_once_its_lease_has_expired(make_env):
    env = make_env()
    sessions_docs.update_session(env.db, UID, SID, {
        "steps.transcribe.stt_start_owner": "dead", "steps.transcribe.stt_start_until":
        T0 + timedelta(seconds=60),
    })  # fmt: skip
    env.start()
    assert env.stt.submits == 0
    assert env.queue.delays == [(f"{SID}-recover-dead", 60)]
    env.run_polls()
    assert env.stt.submits == 1 and env.session.state == "detecting"


def test_cancel_during_submit_discards_the_operation(blobs, *, db_factory):
    class CancellingStt(FixtureStt):
        async def start(self, audio, params):
            handle = await super().start(audio, params)
            sessions_docs.update_session(env.db, UID, SID, {"state": "cancelled"})
            return handle

    env = Env(blobs, CancellingStt(), db_factory=db_factory)
    assert env.start().outcome == "cancelled"
    assert env.session.steps["transcribe"].stt_operation is None
    assert env.queue.delays == []


def test_poll_retry_after_provider_error_does_not_resubmit(blobs, *, db_factory):
    stt = FlakyPollStt()
    env = Env(blobs, stt, db_factory=db_factory)
    env.start()
    p = env.queue.pending.pop(0)
    first = env.runner.handle(p, 0)  # retryable: 503, Cloud Tasks retries the same task
    assert (first.status_code, first.outcome) == (503, "retry")
    assert env.runner.handle(p, 1).outcome == "done"
    assert stt.submits == 1
    assert env.session.state == "detecting"


def test_provider_error_twice_fails_transcription(blobs, *, db_factory):
    stt = FlakyPollStt()
    env = Env(blobs, stt, db_factory=db_factory)
    env.start()
    p = env.queue.pending.pop(0)
    stt.fail_next = True
    env.runner.handle(p, 0)
    stt.fail_next = True
    assert env.runner.handle(p, 1).outcome == "failed"
    assert env.session.error.code == "transcription_failed"
    assert stt.submits == 1


def test_duplicate_poll_after_done_deduplicates_detection(make_env):
    env = make_env()
    env.start()
    p = env.queue.pending[0]
    env.run_polls()
    assert env.poll(p.n).status_code == 200
    assert len(env.detection_tasks) == 1 and env.session.state == "detecting"


# ---- time limit ----


def test_polls_stop_at_the_time_limit(blobs, *, db_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), db_factory=db_factory)
    env.start()
    env.run_polls()
    s = env.session
    assert (s.state, s.error.code, s.error.step) == ("failed", "transcription_failed", "transcribe")
    assert s.steps["transcribe"].status == "failed"
    assert sessions_docs.get_status(env.db, UID, SID).error_code == "transcription_failed"
    polls = [d for d in env.queue.delays if "-poll-" in d[0]]
    assert 70 <= len(polls) <= 90  # about 20 min / 15 s
    assert env.clock.now - T0 <= timedelta(minutes=21)
    assert env.detection_tasks == []


def test_a_result_at_the_limit_is_still_taken(blobs, *, db_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}), db_factory=db_factory)
    env.start()
    env.clock.advance(Settings(env="test").stt_time_limit_s)
    env.runner.handle(env.queue.pending.pop(0), 0)
    assert env.session.state == "detecting"


# ---- outcome checks ----


@pytest.mark.parametrize(
    ("counts", "code"),
    [
        ({}, "no_speech"),  # 0 turns
        ({"A": 25, "B": 24}, "no_speech"),  # 49 words
        ({"A": 80}, "speakers_not_separated"),  # one speaker
        ({"A": 95, "B": 5}, "speakers_not_separated"),  # second speaker 5%
        ({"A": 100, "B": 3, "C": 3}, "speakers_not_separated"),  # no second real speaker
    ],
)
def test_bad_transcripts_fail_with_code(make_env, counts, code):
    env = make_env(counts)
    env.start()
    env.run_polls()
    s = env.session
    assert (s.state, s.error.code, s.error.step) == ("failed", code, "transcribe")
    assert not s.transcript_ready and s.steps["transcribe"].status == "failed"
    assert sessions_docs.get_status(env.db, UID, SID).error_code == code
    assert env.detection_tasks == []
    with pytest.raises(NotFoundError):  # nothing stored
        sessions_docs.get_transcript(env.db, UID, SID, TRANSCRIPT_ID)


def test_exactly_fifty_words_and_ten_percent_pass(make_env):
    env = make_env({"A": 45, "B": 5})
    env.start()
    env.run_polls()
    assert env.session.state == "detecting"


@pytest.mark.parametrize(
    ("marker", "code"),
    [
        ("[fail:no_speech]", "no_speech"),
        ("[fail:speakers_not_separated]", "speakers_not_separated"),
        ("[fail:transcription_failed]", "transcription_failed"),
    ],
)
def test_fixture_stt_magic_titles(blobs, marker, code, *, db_factory):
    env = Env(blobs, FixtureStt(), title=f"x {marker}", db_factory=db_factory)
    env.start()
    env.run_polls()
    assert (env.session.state, env.session.error.code) == ("failed", code)


def test_fixture_stt_happy_path_reaches_gate(blobs, *, db_factory):
    env = Env(blobs, FixtureStt(polls_before_ready=1), db_factory=db_factory)
    env.start()
    env.run_polls()
    assert env.session.state == "detecting"


def test_start_without_session_stt_fails_internal(make_env):
    env = make_env()
    sessions_docs.update_session(env.db, UID, SID, {"stt": None})
    assert env.start().outcome == "failed"
    assert env.session.error.code == "internal_error"


def test_not_transcribing_is_a_noop(make_env):
    env = make_env()
    sessions_docs.update_session(env.db, UID, SID, {"state": "deleting"})
    env.start()
    assert env.stt.submits == 0


# ---- app wiring ----


def test_app_dispatches_transcribe_for_a_deleted_session(settings, blobs, *, db_factory):
    from onolys_api.app import create_app

    app = create_app(settings, db=db_factory(blobs), blobs=blobs)
    result = app.state.runner.handle(TaskPayload(kind="transcribe", uid=UID, sid=SID))
    assert (result.status_code, result.outcome) == (200, "gone")


# ---- observability: Chirp operation name + poll progress in the logs ----


def _events(caplog, event):
    import json

    out = []
    for r in caplog.records:
        if r.name.startswith("onolys_api"):
            try:
                d = json.loads(render(r))
            except ValueError:
                continue
            if d.get("event") == event:
                out.append(d)
    return out


def test_start_logs_operation_name(make_env, caplog):
    import logging

    env = make_env()
    with caplog.at_level(logging.INFO):
        env.start()
    (d,) = _events(caplog, "stt_started")
    op = env.session.steps["transcribe"].stt_operation
    assert d["stt_operation"] == tr.operation_name(op)  # the provider id, not the wrapper
    assert (d["session_id"], d["step"]) == (SID, "transcribe")
    assert not any(k in d for k in ("text", "transcript", "uid"))


def test_operation_name_unwraps_the_provider_router_handle():
    import json

    wrapped = json.dumps({"provider": "google-chirp", "handle": "projects/p/operations/123"})
    assert tr.operation_name(wrapped) == "projects/p/operations/123"
    assert tr.operation_name(None) is None


def test_every_poll_logs_number_elapsed_and_operation(blobs, caplog, *, db_factory):
    import logging

    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=2), db_factory=db_factory)
    with caplog.at_level(logging.INFO):
        env.start()
        env.run_polls()
    op = tr.operation_name(env.session.steps["transcribe"].stt_operation)
    polls = [d for d in _events(caplog, "stt_poll") if "poll_n" in d]
    assert [(d["poll_n"], d["elapsed_s"], d["outcome"]) for d in polls] == [
        (1, 15, "pending"), (2, 30, "pending"), (3, 45, "ready"),
    ]  # fmt: skip
    assert all(d["stt_operation"] == op and d["session_id"] == SID for d in polls)
    assert all("transcript" not in d and "text" not in d for d in polls)


# ---- chain hardening: the poll chain cannot silently break ----


class ExplodingQueue(RecQueue):
    """Enqueue of poll tasks fails with `exc` while `fail` is set (Cloud Tasks outage)."""

    def __init__(self, exc) -> None:
        super().__init__()
        self.exc, self.fail = exc, False

    def enqueue(self, payload, delay_s: float = 0.0) -> None:
        if self.fail and payload.key:  # a chain delivery (poll or recovery), not the first task
            raise self.exc
        super().enqueue(payload, delay_s)


def _transient():
    from google.api_core import exceptions as gexc

    return gexc.ServiceUnavailable("tasks down")


def test_next_poll_enqueue_failure_answers_5xx_then_fails_on_the_last_attempt(blobs, *, db_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), db_factory=db_factory)
    env.queue = ExplodingQueue(_transient())
    env.runner.queue = env.queue
    env.start()
    p = env.queue.pending.pop(0)
    env.queue.fail = True
    first = env.runner.handle(p, 0)  # Cloud Tasks must retry this same poll
    assert (first.status_code, first.outcome) == (503, "retry")
    assert env.session.state == "transcribing"
    last = env.runner.handle(p, 1)  # no attempt left: terminal, not silent
    assert (last.status_code, last.outcome) == (200, "failed")
    assert env.session.error.code == "upstream_unavailable"  # transient STT stays retryable


def test_next_poll_enqueue_recovers_on_the_retry(blobs, *, db_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), db_factory=db_factory)
    env.queue = ExplodingQueue(_transient())
    env.runner.queue = env.queue
    env.start()
    p = env.queue.pending.pop(0)
    env.queue.fail = True
    assert env.runner.handle(p, 0).status_code == 503
    env.queue.fail = False
    assert env.runner.handle(p, 1).status_code == 200
    assert [task_name(q) for q in env.queue.pending] == [f"{SID}-poll-2"]


def test_first_poll_enqueue_failure_in_transcribe_is_not_silent(blobs, *, db_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}), db_factory=db_factory)
    env.queue = ExplodingQueue(_transient())
    env.runner.queue = env.queue
    env.queue.fail = True
    assert env.start(0).status_code == 503
    assert env.start(1).outcome == "failed"
    assert env.session.error.code == "upstream_unavailable"
    assert env.stt.submits == 1  # the retry resumed, never re-submitted


def test_permanent_enqueue_error_fails_instead_of_hanging(blobs, *, db_factory):
    from google.api_core import exceptions as gexc

    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), db_factory=db_factory)
    env.queue = ExplodingQueue(gexc.PermissionDenied("no"))
    env.runner.queue = env.queue
    env.start()
    p = env.queue.pending.pop(0)
    env.queue.fail = True
    assert env.runner.handle(p, 0).outcome == "failed"
    assert env.session.state == "failed"


def test_next_poll_is_queued_before_the_provider_is_asked(blobs, *, db_factory):
    """A poll whose worker dies (OOM, timeout, 429 on both attempts) cannot break the chain:
    the next poll is already queued."""
    stt = FlakyPollStt()
    env = Env(blobs, stt, db_factory=db_factory)
    env.start()
    p = env.queue.pending.pop(0)
    assert env.runner.handle(p, 0).status_code == 503  # poll 1 failed
    assert [task_name(q) for q in env.queue.pending] == [f"{SID}-poll-2"]


def test_a_retried_poll_does_not_fork_the_chain(blobs, *, db_factory):
    stt = FlakyPollStt()
    env = Env(blobs, stt, db_factory=db_factory)
    env.start()
    p = env.queue.pending.pop(0)
    env.runner.handle(p, 0)
    env.runner.handle(p, 1)  # retry of the same poll: same next-poll name, deduped
    assert [task_name(q) for q in env.queue.pending if q.kind == "transcribe"] == [f"{SID}-poll-2"]


def test_dangling_poll_does_not_duplicate_detection(make_env):
    env = make_env()
    env.start()
    env.run_polls()
    assert env.session.state == "detecting"
    assert len(env.detection_tasks) == 1


# ---- duration-based cap ----


@pytest.mark.parametrize(
    ("audio_s", "cap"),
    [(None, 1200), (30, 300), (100, 300), (200, 600), (360, 1080), (400, 1200), (3600, 1200)],
)
def test_stt_cap_is_three_times_the_audio_clamped(audio_s, cap):
    assert tr.stt_cap_s(audio_s, Settings(env="test")) == cap


def test_stt_cap_follows_settings():
    from onolys_api.utils.config import Settings

    s = Settings(stt_cap_factor=2.0, stt_cap_min_s=100.0, stt_time_limit_s=500.0)
    assert [tr.stt_cap_s(x, s) for x in (10, 120, 1000, None)] == [100, 240, 500, 500]


def test_start_stores_the_cap_for_this_recording(blobs, *, db_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}), db_factory=db_factory)  # fixture audio: 600 s
    env.start()
    assert env.session.steps["transcribe"].stt_limit_s == 1200


def test_short_recording_fails_after_its_own_cap(blobs, *, db_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), db_factory=db_factory)
    sessions_docs.add_recording(env.db,
        UID, SID, "original", RecordingDoc(gcs_uri="gs://b/x", duration_ms=60_000)
    )
    env.start()
    assert env.session.steps["transcribe"].stt_limit_s == 300
    env.run_polls()
    s = env.session
    assert (s.state, s.error.code) == ("failed", "transcription_failed")
    assert timedelta(seconds=300) <= env.clock.now - T0 <= timedelta(seconds=330)


def test_missing_provider_speaker_is_unknown_and_cannot_pass_separation_gate(blobs, *, db_factory):
    uri = blobs.uri(canonical_key(UID, SID))
    unlabelled = [Word(text="word " * 60, start_ms=0, end_ms=1000)]
    env = Env(blobs, FixtureStt({uri_hash(uri): unlabelled}), db_factory=db_factory)
    env.start()
    env.run_polls()
    assert env.session.state == "failed"
    assert env.session.error.code == "speakers_not_separated"


def test_real_provider_params_do_not_receive_failure_markers_or_titles(blobs, *, db_factory):
    provider = FixtureStt()
    env = Env(
        blobs, provider, title="private title [fail:transcription_failed]",
        settings=Settings(env="test", adapters="real"), db_factory=db_factory,
    )
    env.start()
    assert provider.started[0][1].options == {}
    env.run_polls()
    assert env.session.state == "detecting"


def test_canonical_audio_ref_points_at_canonical_flac(blobs):
    rec = RecordingDoc(gcs_uri="gs://b/x", duration_ms=600_000)
    ref = tr.canonical_audio_ref(blobs, UID, SID, rec)
    assert ref.uri == blobs.uri(canonical_key(UID, SID))
    assert ref.uri.endswith("/audio/canonical.flac")
    assert ref.mime == "audio/flac" and ref.duration_ms == 600_000
