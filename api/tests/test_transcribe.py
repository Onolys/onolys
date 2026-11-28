"""`transcribe` + `transcribe-poll`. Fake clock and queue, no sleeps."""

from datetime import UTC, datetime, timedelta

import pytest
from log_helpers import render

from onolys_api.adapters import AdapterError
from onolys_api.config import Settings
from onolys_api.data.models import (
    RecordingDoc,
    SessionDoc,
    SessionStatusDoc,
    SttInfo,
    transcript_sha256,
)
from onolys_api.data.paths import canonical_key
from onolys_api.jobs import transcribe as tr
from onolys_api.jobs.queue import InProcessQueue, TaskPayload
from onolys_api.jobs.transcribe import make_poll_handler, make_transcribe_handler
from onolys_api.jobs.worker import HandlerSpec, TaskRunner
from onolys_api.repo.base import NotFoundError
from onolys_api.transcription import Word
from onolys_api.transcription.fixture import FixtureStt, uri_hash

pytestmark = pytest.mark.unit
UID, SID = "u1", "s1"
T0 = datetime(2026, 1, 1, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class RecQueue(InProcessQueue):
    def __init__(self) -> None:
        super().__init__()
        self.delays: list[tuple[str, int | None, float]] = []

    def enqueue(self, payload, delay_s: float = 0.0) -> None:
        self.delays.append((payload.kind, payload.n, delay_s))
        super().enqueue(payload, delay_s)


class FlakyPollStt(FixtureStt):
    """First `poll` raises a retryable provider error."""

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.fail_next = True

    async def poll(self, handle):
        if self.fail_next:
            self.fail_next = False
            raise AdapterError("upstream_unavailable")
        return await super().poll(handle)


def words(counts: dict[str, int]) -> list[Word]:
    out, t = [], 0
    for spk, n in counts.items():
        for i in range(n):
            out.append(Word(text=f"w{i}", start_ms=t, end_ms=t + 300, speaker=spk))
            t += 300
        t += 3000  # gap: separate turns
    return out


class Env:
    def __init__(self, blobs, stt, title=None, *, repo_factory, settings=None) -> None:
        self.clock = Clock()
        self.repo = repo_factory(blobs)
        self.blobs = blobs
        self.queue = RecQueue()
        self.stt = stt
        self.hook_calls: list[tuple[str, str]] = []
        self.runner = TaskRunner(self.repo, self.queue, self.clock)
        self.runner.register(
            "transcribe",
            HandlerSpec(make_transcribe_handler(blobs, stt, settings=settings or Settings(env="test", adapters="stub")), step="transcribe", complete=False),
        )
        self.runner.register(
            "transcribe-poll",
            HandlerSpec(make_poll_handler(blobs, stt, self.hook), step="transcribe", claim=False),
        )
        self.repo.create_session(
            UID, SID,
            SessionDoc(uid=UID, state="transcribing", step="transcribe", title=title,
                       stt=SttInfo(provider="p", model="m", language="en")),
            SessionStatusDoc(uid=UID, state="transcribing", step="transcribe", progress=20),
        )  # fmt: skip
        self.repo.add_recording(
            UID, SID, "original", RecordingDoc(gcs_uri="gs://b/x", duration_ms=600_000)
        )

    def hook(self, repo, queue, uid, sid) -> None:
        self.hook_calls.append((uid, sid))

    def start(self, retry: int = 0):
        return self.runner.handle(TaskPayload(kind="transcribe", uid=UID, sid=SID), retry)

    def poll(self, n: int, retry: int = 0):
        return self.runner.handle(TaskPayload(kind="transcribe-poll", uid=UID, sid=SID, n=n), retry)

    def run_polls(self, limit: int = 200) -> None:
        """Deliver queued polls in order, advancing the clock by each poll's delay."""
        for _ in range(limit):
            if not self.queue.pending:
                return
            p = self.queue.pending.pop(0)
            self.clock.advance(self.queue.delays[-1][2])
            self.runner.handle(p, 0)
        raise AssertionError("poll limit")

    @property
    def session(self):
        return self.repo.get_session(UID, SID)


def fixture_stt(blobs, counts, **kw) -> FixtureStt:
    uri = blobs.uri(canonical_key(UID, SID))
    return FixtureStt({uri_hash(uri): words(counts)}, **kw)


@pytest.fixture
def make_env(blobs, *, repo_factory):
    def make(counts=None, stt=None, title=None) -> Env:
        return Env(
            blobs,
            stt or fixture_stt(blobs, {"A": 60, "B": 60} if counts is None else counts),
            title,
            repo_factory=repo_factory,
        )

    return make


# ---- success ----


def test_start_stores_operation_and_enqueues_delayed_poll(make_env):
    env = make_env()
    assert env.start().status_code == 200
    s = env.session
    assert env.stt.submits == 1
    assert s.steps["transcribe"].stt_operation.startswith("fixture:")
    assert s.steps["transcribe"].status == "pending"  # released: a redelivery can resume
    assert s.state == "transcribing"
    assert env.queue.delays == [("transcribe-poll", 1, 15)]
    assert env.hook_calls == []


def test_start_passes_canonical_audio_and_session_params(blobs, *, repo_factory):
    stt = FixtureStt()
    env = Env(blobs, stt, title="my title", repo_factory=repo_factory)
    env.start()
    audio, params = stt.started[0]
    assert audio.uri == blobs.uri(canonical_key(UID, SID))
    assert audio.mime == "audio/flac" and audio.duration_ms == 600_000
    assert (params.provider, params.model, params.language) == ("p", "m", "en")
    assert (params.diarization, params.speakers_min, params.speakers_max) == (True, 2, 2)
    assert params.options == {"stub_hint": "ok"}


def test_polls_until_ready_then_awaiting_input(make_env, blobs, *, repo_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=2), repo_factory=repo_factory)
    env.start()
    env.run_polls()
    # poll 3 queued poll 4 before it found the transcript; poll 4 then found the step done
    assert env.queue.delays == [("transcribe-poll", n, 15) for n in (1, 2, 3, 4)]
    s = env.session
    assert (s.state, s.transcript_ready) == ("awaiting_input", True)
    assert s.steps["transcribe"].status == "done" and s.error is None
    st = env.repo.get_status(UID, SID)
    assert (st.state, st.transcript_ready, st.progress) == ("awaiting_input", True, 40)
    assert len(env.repo.get_transcript(UID, SID, tr.TRANSCRIPT_ID).transcript.turns) == 2
    assert env.hook_calls == [(UID, SID)]
    assert env.stt.submits == 1
    stored = env.repo.get_transcript(UID, SID, tr.TRANSCRIPT_ID).transcript
    assert "stt_run" not in stored.model_dump()
    doc = env.repo.get_transcript(UID, SID, tr.TRANSCRIPT_ID, resolve=False)
    assert doc.sha256 == transcript_sha256(stored)
    assert doc.language == (stored.language or s.language)
    assert s.stt.run.provider == "fixture"
    assert s.stt.run.adapter_version == "fixture-1"


def test_three_speakers_reach_the_gate(make_env):
    env = make_env({"A": 100, "B": 60, "C": 20})  # smallest has 11%, second has 33%
    env.start()
    env.run_polls()
    s = env.session
    assert s.state == "awaiting_input" and s.transcript_ready
    turns = env.repo.get_transcript(UID, SID, tr.TRANSCRIPT_ID).transcript.turns
    assert {t.speaker for t in turns} == {"S1", "S2", "S3"}
    assert env.hook_calls == [(UID, SID)]


def test_large_transcript_is_stored_as_a_pointer(make_env):
    env = make_env({"A": 60_000, "B": 60_000})
    env.start()
    env.run_polls()
    raw = env.repo.get_transcript(UID, SID, tr.TRANSCRIPT_ID, resolve=False)
    assert raw.transcript is None and raw.pointer is not None
    assert raw.pointer.size_bytes > 500 * 1024
    resolved = env.repo.get_transcript(UID, SID, tr.TRANSCRIPT_ID)
    assert raw.sha256 == transcript_sha256(resolved.transcript)
    assert raw.language == (resolved.transcript.language or env.session.language)
    assert env.session.state == "awaiting_input"


# ---- exactly-once start ----


def test_redelivered_transcribe_resumes_and_never_resubmits(make_env):
    env = make_env()
    env.start()
    op = env.session.steps["transcribe"].stt_operation
    env.start()  # redelivery (also covers a retry after a crash past the stored handle)
    env.start(retry=1)
    assert env.stt.submits == 1
    assert env.session.steps["transcribe"].stt_operation == op
    assert [d for d in env.queue.delays if d[0] == "transcribe-poll"][0] == (
        "transcribe-poll",
        1,
        15,
    )
    env.run_polls()
    assert env.session.state == "awaiting_input" and env.stt.submits == 1


def test_start_after_done_is_a_duplicate(make_env):
    env = make_env()
    env.start()
    env.run_polls()
    assert env.start().outcome == "duplicate"
    assert env.stt.submits == 1 and env.hook_calls == [(UID, SID)]


def test_poll_retry_after_provider_error_does_not_resubmit(blobs, *, repo_factory):
    stt = FlakyPollStt()
    env = Env(blobs, stt, repo_factory=repo_factory)
    env.start()
    p = env.queue.pending.pop(0)
    first = env.runner.handle(p, 0)  # retryable: 503, Cloud Tasks retries the same task
    assert (first.status_code, first.outcome) == (503, "retry")
    assert env.runner.handle(p, 1).outcome == "done"
    assert stt.submits == 1
    assert env.session.state == "awaiting_input"


def test_provider_error_twice_fails_transcription(blobs, *, repo_factory):
    stt = FlakyPollStt()
    env = Env(blobs, stt, repo_factory=repo_factory)
    env.start()
    p = env.queue.pending.pop(0)
    stt.fail_next = True
    env.runner.handle(p, 0)
    stt.fail_next = True
    assert env.runner.handle(p, 1).outcome == "failed"
    assert env.session.error.code == "transcription_failed"
    assert stt.submits == 1


def test_duplicate_poll_after_done_is_a_noop(make_env):
    env = make_env()
    env.start()
    p = env.queue.pending[0]
    env.run_polls()
    assert env.poll(p.n).status_code == 200
    assert env.hook_calls == [(UID, SID)] and env.session.state == "awaiting_input"


# ---- time limit ----


def test_polls_stop_at_the_time_limit(blobs, *, repo_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), repo_factory=repo_factory)
    env.start()
    env.run_polls()
    s = env.session
    assert (s.state, s.error.code, s.error.step) == ("failed", "transcription_failed", "transcribe")
    assert s.steps["transcribe"].status == "failed"
    assert env.repo.get_status(UID, SID).error_code == "transcription_failed"
    polls = [d for d in env.queue.delays if d[0] == "transcribe-poll"]
    assert 70 <= len(polls) <= 90  # about 20 min / 15 s
    assert env.clock.now - T0 <= timedelta(minutes=21)
    assert env.hook_calls == []


def test_a_result_at_the_limit_is_still_taken(blobs, *, repo_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}), repo_factory=repo_factory)
    env.start()
    env.clock.advance(tr.STT_TIME_LIMIT_S + 5)
    env.runner.handle(env.queue.pending.pop(0), 0)
    assert env.session.state == "awaiting_input"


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
    assert env.repo.get_status(UID, SID).error_code == code
    assert env.hook_calls == []
    with pytest.raises(NotFoundError):  # nothing stored
        env.repo.get_transcript(UID, SID, tr.TRANSCRIPT_ID)


def test_exactly_fifty_words_and_ten_percent_pass(make_env):
    env = make_env({"A": 45, "B": 5})
    env.start()
    env.run_polls()
    assert env.session.state == "awaiting_input"


@pytest.mark.parametrize(
    ("marker", "code"),
    [
        ("[fail:no_speech]", "no_speech"),
        ("[fail:speakers_not_separated]", "speakers_not_separated"),
        ("[fail:transcription_failed]", "transcription_failed"),
    ],
)
def test_fixture_stt_magic_titles(blobs, marker, code, *, repo_factory):
    env = Env(blobs, FixtureStt(), title=f"x {marker}", repo_factory=repo_factory)
    env.start()
    env.run_polls()
    assert (env.session.state, env.session.error.code) == ("failed", code)


def test_fixture_stt_happy_path_reaches_gate(blobs, *, repo_factory):
    env = Env(blobs, FixtureStt(polls_before_ready=1), repo_factory=repo_factory)
    env.start()
    env.run_polls()
    assert env.session.state == "awaiting_input"


def test_start_without_session_stt_fails_internal(make_env):
    env = make_env()
    env.repo.update_session(UID, SID, {"stt": None})
    assert env.start().outcome == "failed"
    assert env.session.error.code == "internal_error"


def test_not_transcribing_is_a_noop(make_env):
    env = make_env()
    env.repo.update_session(UID, SID, {"state": "deleting"})
    env.start()
    assert env.stt.submits == 0


# ---- app wiring ----


def test_app_registers_both_handlers(settings, blobs, *, repo_factory):
    from onolys_api.app import create_app

    app = create_app(settings, repo=repo_factory(blobs), blobs=blobs)
    assert app.state.runner.has("transcribe") and app.state.runner.has("transcribe-poll")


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


def test_start_logs_operation_name_and_stt_started(make_env, caplog):
    import logging

    env = make_env()
    with caplog.at_level(logging.INFO):
        env.start()
    (d,) = _events(caplog, "stt_started")
    op = env.session.steps["transcribe"].stt_operation
    assert d["stt_operation"] == op  # bare handle (no wrapper) is logged as is
    assert d["stt_started"] == T0.isoformat()
    assert (d["session_id"], d["step"]) == (SID, "transcribe")
    assert not any(k in d for k in ("text", "transcript", "uid"))


def test_operation_name_unwraps_the_provider_router_handle():
    import json

    wrapped = json.dumps({"provider": "google-chirp", "handle": "projects/p/operations/123"})
    assert tr.operation_name(wrapped) == "projects/p/operations/123"
    assert tr.operation_name("fake:abc") == "fake:abc"
    assert tr.operation_name(None) is None


def test_every_poll_logs_number_elapsed_and_operation(blobs, caplog, *, repo_factory):
    import logging

    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=2), repo_factory=repo_factory)
    with caplog.at_level(logging.INFO):
        env.start()
        env.run_polls()
    op = env.session.steps["transcribe"].stt_operation
    polls = _events(caplog, "stt_poll")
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
        if self.fail and payload.kind == "transcribe-poll":
            raise self.exc
        super().enqueue(payload, delay_s)


def _transient():
    from google.api_core import exceptions as gexc

    return gexc.ServiceUnavailable("tasks down")


def test_next_poll_enqueue_failure_answers_5xx_then_fails_on_the_last_attempt(blobs, *, repo_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), repo_factory=repo_factory)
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


def test_next_poll_enqueue_recovers_on_the_retry(blobs, *, repo_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), repo_factory=repo_factory)
    env.queue = ExplodingQueue(_transient())
    env.runner.queue = env.queue
    env.start()
    p = env.queue.pending.pop(0)
    env.queue.fail = True
    assert env.runner.handle(p, 0).status_code == 503
    env.queue.fail = False
    assert env.runner.handle(p, 1).status_code == 200
    assert [(q.kind, q.n) for q in env.queue.pending] == [("transcribe-poll", 2)]


def test_first_poll_enqueue_failure_in_transcribe_is_not_silent(blobs, *, repo_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}), repo_factory=repo_factory)
    env.queue = ExplodingQueue(_transient())
    env.runner.queue = env.queue
    env.queue.fail = True
    assert env.start(0).status_code == 503
    assert env.start(1).outcome == "failed"
    assert env.session.error.code == "upstream_unavailable"
    assert env.stt.submits == 1  # the retry resumed, never re-submitted


def test_permanent_enqueue_error_fails_instead_of_hanging(blobs, *, repo_factory):
    from google.api_core import exceptions as gexc

    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), repo_factory=repo_factory)
    env.queue = ExplodingQueue(gexc.PermissionDenied("no"))
    env.runner.queue = env.queue
    env.start()
    p = env.queue.pending.pop(0)
    env.queue.fail = True
    assert env.runner.handle(p, 0).outcome == "failed"
    assert env.session.state == "failed"


def test_next_poll_is_queued_before_the_provider_is_asked(blobs, *, repo_factory):
    """A poll whose worker dies (OOM, timeout, 429 on both attempts) cannot break the chain:
    the next poll is already queued."""
    stt = FlakyPollStt()
    env = Env(blobs, stt, repo_factory=repo_factory)
    env.start()
    p = env.queue.pending.pop(0)
    assert env.runner.handle(p, 0).status_code == 503  # poll 1 failed
    assert [(q.kind, q.n) for q in env.queue.pending] == [("transcribe-poll", 2)]


def test_a_retried_poll_does_not_fork_the_chain(blobs, *, repo_factory):
    stt = FlakyPollStt()
    env = Env(blobs, stt, repo_factory=repo_factory)
    env.start()
    p = env.queue.pending.pop(0)
    env.runner.handle(p, 0)
    env.runner.handle(p, 1)  # retry of the same poll: same next-poll name, deduped
    assert [(q.kind, q.n) for q in env.queue.pending] == [("transcribe-poll", 2)]


def test_dangling_poll_after_the_session_finished_is_a_noop(make_env):
    env = make_env()
    env.start()
    env.run_polls()
    assert env.session.state == "awaiting_input"
    assert env.hook_calls == [(UID, SID)]  # first-run gate ran exactly once


# ---- duration-based cap ----


@pytest.mark.parametrize(
    ("audio_s", "cap"),
    [(None, 1200), (30, 300), (100, 300), (200, 600), (360, 1080), (400, 1200), (3600, 1200)],
)
def test_stt_cap_is_three_times_the_audio_clamped(audio_s, cap):
    assert tr.stt_cap_s(audio_s) == cap


def test_stt_cap_follows_settings():
    from onolys_api.config import Settings

    s = Settings(stt_cap_factor=2.0, stt_cap_min_s=100.0, stt_time_limit_s=500.0)
    assert [tr.stt_cap_s(x, s) for x in (10, 120, 1000, None)] == [100, 240, 500, 500]


def test_start_stores_the_cap_for_this_recording(blobs, *, repo_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}), repo_factory=repo_factory)  # fixture audio: 600 s
    env.start()
    assert env.session.steps["transcribe"].stt_limit_s == 1200


def test_short_recording_fails_after_its_own_cap(blobs, *, repo_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), repo_factory=repo_factory)
    env.repo.add_recording(
        UID, SID, "original", RecordingDoc(gcs_uri="gs://b/x", duration_ms=60_000)
    )
    env.start()
    assert env.session.steps["transcribe"].stt_limit_s == 300
    env.run_polls()
    s = env.session
    assert (s.state, s.error.code) == ("failed", "transcription_failed")
    assert timedelta(seconds=300) <= env.clock.now - T0 <= timedelta(seconds=330)


def test_a_session_without_a_stored_cap_uses_the_maximum(blobs, *, repo_factory):
    env = Env(blobs, fixture_stt(blobs, {"A": 60, "B": 60}, polls_before_ready=10**6), repo_factory=repo_factory)
    env.start()
    env.repo.update_session(UID, SID, {"steps.transcribe.stt_limit_s": None})
    env.clock.advance(1190)
    env.runner.handle(env.queue.pending.pop(0), 0)
    assert env.session.state == "transcribing"  # 1190 s < 1200 s
    env.clock.advance(20)
    env.runner.handle(env.queue.pending.pop(0), 0)
    assert env.session.state == "failed"


def test_missing_provider_speaker_is_unknown_and_cannot_pass_separation_gate(blobs, *, repo_factory):
    uri = blobs.uri(canonical_key(UID, SID))
    unlabelled = [Word(text="word " * 60, start_ms=0, end_ms=1000)]
    env = Env(blobs, FixtureStt({uri_hash(uri): unlabelled}), repo_factory=repo_factory)
    env.start()
    env.run_polls()
    assert env.session.state == "failed"
    assert env.session.error.code == "speakers_not_separated"


def test_real_provider_params_do_not_receive_failure_markers_or_titles(blobs, *, repo_factory):
    provider = FixtureStt()
    env = Env(
        blobs, provider, title="private title [fail:transcription_failed]",
        settings=Settings(env="test", adapters="real"), repo_factory=repo_factory,
    )
    env.start()
    assert provider.started[0][1].options == {}
    env.run_polls()
    assert env.session.state == "awaiting_input"
