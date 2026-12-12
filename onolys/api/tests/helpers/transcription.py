"""The `transcribe` step and its poll chain. Fake clock and queue, no sleeps."""

from datetime import UTC, datetime, timedelta

import pytest
from onolys_engine import Transcript, fixture_client

from onolys_api.external.cloud_tasks.queue import InProcessQueue, TaskPayload
from onolys_api.external.stt.providers import FixtureStt, uri_hash
from onolys_api.external.stt.types import AudioRef, SttAdapter, SttParams, Word
from onolys_api.pipeline.clinician_detection import make_detect_clinician_handler
from onolys_api.pipeline.engine import coded_input_error
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import (
    RecordingDoc,
    SessionDoc,
    SessionStatusDoc,
    SttInfo,
)
from onolys_api.sessions.state import advance
from onolys_api.tasks.handlers import HANDLER_SPECS, task_name
from onolys_api.tasks.runner import TaskRunner
from onolys_api.transcription.transcribe import make_transcribe_handler
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import MITI_EVALUATION
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import AdapterError
from onolys_api.utils.paths import canonical_key

UID, SID = "u1", "s1"
T0 = datetime(2026, 1, 1, tzinfo=UTC)


async def run_stt_fixture(adapter: SttAdapter, audio: AudioRef, params: SttParams) -> Transcript:
    """Collect a fixture transcript without waiting on a real provider."""
    handle = await adapter.start(audio, params)
    for _ in range(5):
        if completion := await adapter.poll(handle):
            return completion.transcript
    raise AssertionError("STT fixture did not finish within five polls")


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class RecQueue(InProcessQueue):
    def __init__(self) -> None:
        super().__init__(task_name_fn=task_name)
        self.delays: list[tuple[str, float]] = []  # (task name, delay)

    def enqueue(self, payload, delay_s: float = 0.0) -> None:
        self.delays.append((task_name(payload), delay_s))
        super().enqueue(payload, delay_s)


class FlakyPollStt(FixtureStt):
    """First `poll` raises a retryable provider error."""

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.fail_next = True

    async def poll(self, handle):
        if self.fail_next:
            self.fail_next = False
            raise AdapterError(ErrorCode.UPSTREAM_UNAVAILABLE)
        return await super().poll(handle)


def words(counts: dict[str, int]) -> list[Word]:
    out, t = [], 0
    for spk, n in counts.items():
        for i in range(n):
            out.append(Word(text=f"w{i}", start_ms=t, end_ms=t + 300, speaker=spk))
            t += 300
        t += 3000  # gap: separate turns
    return out


class CountingLLM:
    """The offline fixture client, counting calls; `fail` is raised by every call, `on_call`
    runs first (e.g. to cancel the session mid-detection)."""

    def __init__(self, fail: BaseException | None = None, on_call=None) -> None:
        self.inner = fixture_client(MITI_EVALUATION, "ok")
        self.calls = 0
        self.fail = fail
        self.on_call = on_call

    async def decide(self, request, metrics=None):
        self.calls += 1
        if self.on_call is not None:
            self.on_call()
        if self.fail is not None:
            raise self.fail
        return await self.inner.decide(request, metrics)


class Env:
    def __init__(self, blobs, stt, title=None, *, db_factory, settings=None,
                 llm=None) -> None:
        self.llm = llm or CountingLLM()
        self.clock = Clock()
        self.db = db_factory(blobs)
        self.blobs = blobs
        self.queue = RecQueue()
        self.stt = stt

        configured = settings or Settings(env="test", adapters="stub")
        self.runner = TaskRunner(
            self.db,
            self.queue,
            self.clock,
            handlers={
                "transcribe": HANDLER_SPECS["transcribe"].bind(
                    make_transcribe_handler(
                        blobs,
                        stt,
                        settings=configured,
                        coded_input_error=coded_input_error,
                    ),
                ),
                "detect-clinician": HANDLER_SPECS["detect-clinician"].bind(
                    make_detect_clinician_handler(
                        lambda _session: self.llm, code_version="test",
                    ),
                ),
            },
            advance=advance,
        )

        sessions_docs.create_session(self.db,
            UID, SID,
            SessionDoc(uid=UID, state="transcribing", step="transcribe", title=title,
                       stt=SttInfo(provider="p", model="m", language="en"),
                       stage_started_at=T0, rating_submitted=True, change_goal="Walk more"),
            SessionStatusDoc(uid=UID, state="transcribing", step="transcribe", progress=20),
        )  # fmt: skip
        sessions_docs.add_recording(self.db,
            UID, SID, "original", RecordingDoc(gcs_uri="gs://b/x", duration_ms=600_000)
        )

    def start(self, retry: int = 0):
        return self.runner.handle(TaskPayload(kind="transcribe", uid=UID, sid=SID), retry)

    def poll(self, n: int, retry: int = 0):
        payload = TaskPayload(kind="transcribe", uid=UID, sid=SID, n=n, key=f"poll-{n}")
        return self.runner.handle(payload, retry)

    def run_polls(self, limit: int = 200) -> None:
        """Deliver pending STT polls, advancing the clock by their recorded delays."""
        for _ in range(limit):
            payload = next((p for p in self.queue.pending if p.kind == "transcribe"), None)
            if payload is None:
                return
            self.queue.pending.remove(payload)
            delay = next(delay for name, delay in self.queue.delays if name == task_name(payload))
            self.clock.advance(delay)
            self.runner.handle(payload)
        raise AssertionError("poll limit")

    @property
    def detection_tasks(self):
        return [p for p in self.queue.pending if p.kind == "detect-clinician"]

    @property
    def session(self):
        return sessions_docs.get_session(self.db, UID, SID)


def fixture_stt(blobs, counts, **kw) -> FixtureStt:
    uri = blobs.uri(canonical_key(UID, SID))
    return FixtureStt({uri_hash(uri): words(counts)}, **kw)


@pytest.fixture
def make_env(blobs, *, db_factory):
    def make(counts=None, stt=None, title=None, llm=None) -> Env:
        return Env(
            blobs,
            stt or fixture_stt(blobs, {"A": 60, "B": 60} if counts is None else counts),
            title,
            db_factory=db_factory,
            llm=llm,
        )

    return make
