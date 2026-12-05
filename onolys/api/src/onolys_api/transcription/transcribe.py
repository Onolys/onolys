"""The `transcribe` step: every delivery of an STT job runs the shared `SttPollChain`.

The first delivery comes from `validate`. It takes the submission lease (`stt_start_owner`,
`stt_start_until` on the step), calls `Stt.start` once, stores the handle as
`steps.transcribe.stt_operation` and queues poll 1 (`{sid}-poll-1`, ~15 s later). A delivery that
dies mid-submit is recovered after its lease expires, under a fresh task name, instead of
submitting twice. (A crash between `start` returning and the handle being stored can still
submit twice: the provider API offers no idempotency key.) Each poll asks `Stt.poll` once; no
result queues the next poll until the time budget is spent, then `transcription_failed`. The
budget runs from the moment the session entered `transcribing` and is
`clamp(factor x audio duration, min, max)` (settings, default 3x, 300 s..1200 s), stored on the
step as `stt_limit_s`. The next poll is queued BEFORE the provider is asked, so a poll that dies
(or whose retries run out) cannot break the chain; a failed enqueue fails the delivery (5xx,
Cloud Tasks retries it; terminal `transcription_failed` on the last attempt). A chain that still
stops is failed lazily on read (`sessions/sweep.py`).

A finished transcript is checked (`no_speech`, `speakers_not_separated`), then one cheap model
call detects the clinician (skipped when every turn already has a role). The transcript is stored
(pointer when over 500 KB, by the db), and ONE transaction moves the session to `awaiting_input`
with `transcript_ready`, `clinician_speaker` and `clinician_detection`; only after that commit
does the first-run hook start the run.
Logs carry codes and ids only, never transcript text.
"""

import asyncio
import json
import threading
import time
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from typing import Any

from onolys_engine import CodedSpan, MetricsCollector, Transcript

from onolys_api.external.cloud_tasks.queue import TaskPayload, TaskQueue
from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import Db, in_transaction, owned
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.external.stt.chain import SttEnqueueError, SttJob, SttPollChain
from onolys_api.external.stt.providers import stub_hint
from onolys_api.external.stt.types import AudioRef, SttAdapter, SttParams
from onolys_api.pipeline.engine import detect_clinician
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.models import RecordingDoc, SessionDoc, StepRecord
from onolys_api.tasks.errors import Cancelled, PermanentError, RetryableError
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.runner import TaskContext
from onolys_api.utils import log, paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    CANONICAL_MIME,
    MAX_ATTEMPTS,
    SESSION_AWAITING_INPUT,
    SESSION_CANCELLED,
    SESSION_RUNNING,
    SESSION_TRANSCRIBING,
    STT_MIN_SECOND_SPEAKER_SHARE,
    STT_POLL_INTERVAL_S,
    STUB_HINT_KEY,
    TASK_DEADLINE_S,
    TASK_DONE,
    TASK_TRANSCRIBE,
    TRANSCRIPT_ID,
    TRANSCRIPT_MIN_WORDS,
)
from onolys_api.utils.error_codes import RETRYABLE_CODES, ErrorCode
from onolys_api.utils.errors import AdapterError, ApiError
from onolys_api.utils.transcript_input import inferred_clinician_speaker

# states a redelivery can find after the one write: roles are set, no model call is repeated
AFTER_TRANSCRIBE = (SESSION_AWAITING_INPUT, SESSION_RUNNING)

FirstRunHook = Callable[[Db, TaskQueue, str, str], None]


def canonical_audio_ref(blobs: BlobStore, uid: str, sid: str, recording: RecordingDoc) -> AudioRef:
    """Point STT at the canonical FLAC and include the recorded duration."""
    return AudioRef(
        uri=blobs.uri(paths.canonical_key(uid, sid)),
        mime=CANONICAL_MIME,
        duration_ms=recording.duration_ms,
    )


def run_sync(coro) -> Any:
    """Run an adapter coroutine from a sync handler (threadpool worker; also safe in a loop)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    box: list[Any] = []

    def target() -> None:
        try:
            box.append((True, asyncio.run(coro)))
        except BaseException as e:  # noqa: BLE001 - re-raised below
            box.append((False, e))

    t = threading.Thread(target=target)
    t.start()
    t.join()
    ok, val = box[0]
    if not ok:
        raise val
    return val


def _provider_error(e: AdapterError, ctx: TaskContext) -> Exception:
    """Retryable provider errors retry once; everything else (and the last attempt) is the
    public `transcription_failed`."""
    known = ErrorCode.from_code(e.code)
    if known is not None and known.code in RETRYABLE_CODES and ctx.attempt < MAX_ATTEMPTS:
        return RetryableError(known)
    return PermanentError(ErrorCode.TRANSCRIPTION_FAILED)


def check_transcript(transcript: Transcript) -> ErrorCode | None:
    """The failure code for a finished transcript, or None when it can reach the gate.

    `no_speech`: no turns or under 50 words. `speakers_not_separated`: fewer than 2 speakers,
    or the second-largest speaker has under 10% of the words (with 3+ speakers a small extra
    speaker is fine; the gate lists them all).
    """
    per_speaker: Counter[str] = Counter()
    total = 0
    for turn in transcript.turns:
        n = len(turn.text.split())
        total += n
        if turn.speaker != "unknown":
            per_speaker[turn.speaker] += n
    if not transcript.turns or total < TRANSCRIPT_MIN_WORDS:
        return ErrorCode.NO_SPEECH
    ranked = [n for _, n in per_speaker.most_common()]
    if len(ranked) < 2 or ranked[1] < STT_MIN_SECOND_SPEAKER_SHARE * total:
        return ErrorCode.SPEAKERS_NOT_SEPARATED
    return None


def operation_name(handle: Any) -> str | None:
    """The provider operation name inside a stored STT handle (ids only, never text).

    Every adapter stores `{"provider", "handle"}` JSON; `handle` is the provider's own id.
    """
    if handle is None:
        return None
    return json.loads(handle)["handle"]


def stt_cap_s(audio_s: float | None, settings: Settings) -> float:
    """The poll cap for a recording: `clamp(factor x duration, min, max)`; the maximum when the
    duration is unknown."""
    s = settings
    if audio_s is None:
        return s.stt_time_limit_s
    return min(s.stt_time_limit_s, max(s.stt_cap_min_s, s.stt_cap_factor * audio_s))


def _update_if_unchanged(
    db: Db, uid: str, sid: str, expected: SttJob, fields: dict[str, Any]
) -> bool:
    """Apply `fields` to the session only if it is still `transcribing` and the stored handle
    and submission lease are exactly `expected`'s. False: another delivery changed the job."""
    ref = db.client.document(paths.session(sid))

    def txn_fn(txn) -> bool:
        snap = owned(ref, uid, transaction=txn)
        doc = snap.to_dict() or {}
        rec = (doc.get("steps") or {}).get(TASK_TRANSCRIBE) or {}
        stored = (rec.get("stt_operation"), rec.get("stt_start_owner"), rec.get("stt_start_until"))
        if doc.get("state") != SESSION_TRANSCRIBING or stored != (
            expected.handle, expected.start_owner, expected.start_until
        ):  # fmt: skip
            return False
        txn.update(ref, {**{f"steps.{TASK_TRANSCRIBE}.{k}": v for k, v in fields.items()},
                         "updated_at": utcnow()})  # fmt: skip
        return True

    return in_transaction(db, txn_fn)


def make_transcribe_handler(
    blobs: BlobStore,
    stt: SttAdapter,
    first_run_hook: FirstRunHook,
    *,
    settings: Settings,
    coded_input_error: Callable[[Transcript, CodedSpan | None], ErrorCode | None],
    ensure_active: Callable,
    advance: Callable,
    llm_factory: Callable[[SessionDoc], Any],
) -> Handler:
    """The chain's submission lease guards the job, and the step record is finished here.
    The caller supplies lifecycle
    hooks and the first-run gate bound to its settings (cap, code version)."""

    def finish(ctx: TaskContext) -> None:
        sessions_docs.update_session(ctx.db,
            ctx.uid, ctx.sid,
            {
                f"steps.{TASK_TRANSCRIBE}.status": TASK_DONE,
                f"steps.{TASK_TRANSCRIBE}.ended": ctx.clock(),
                f"steps.{TASK_TRANSCRIBE}.error": None,
            },
        )  # fmt: skip

    def transcribe(ctx: TaskContext) -> None:
        uid, sid = ctx.uid, ctx.sid
        session = sessions_docs.get_session(ctx.db, uid, sid)
        if session.state == SESSION_CANCELLED:
            raise Cancelled()
        rec = session.steps.get(TASK_TRANSCRIBE) or StepRecord()
        if rec.status in ("done", "failed"):
            return
        if session.state in AFTER_TRANSCRIBE:  # advanced earlier, crashed before the rest
            finish(ctx)
            first_run_hook(ctx.db, ctx.queue, uid, sid)
            return
        if session.state != SESSION_TRANSCRIBING:
            return
        recs = sessions_docs.list_recordings(ctx.db, uid, sid)
        if not recs or session.stt is None:
            raise PermanentError(ErrorCode.INTERNAL_ERROR)
        recording, info = recs[0], session.stt
        limit = stt_cap_s(
            None if recording.duration_ms is None else recording.duration_ms / 1000, settings
        )
        n = ctx.payload.n or 0
        queued_at = session.stage_started_at or session.updated_at
        job = SttJob(
            queued_at=queued_at, handle=rec.stt_operation,
            start_owner=rec.stt_start_owner, start_until=rec.stt_start_until,
        )  # fmt: skip

        async def start() -> str:
            params = SttParams(
                provider=info.provider,
                model=info.model,
                language=info.language or session.language,
                options=(
                    {STUB_HINT_KEY: stub_hint(session.title)} if settings.adapters == "stub" else {}
                ),
            )
            return await stt.start(canonical_audio_ref(blobs, uid, sid, recording), params)

        async def claim_start(job: SttJob, owner: str, until: datetime) -> bool:
            return _update_if_unchanged(
                ctx.db, uid, sid, job,
                {"stt_start_owner": owner, "stt_start_until": until, "stt_limit_s": limit},
            )  # fmt: skip

        async def publish_handle(job: SttJob, handle: str) -> bool:
            if not _update_if_unchanged(ctx.db, uid, sid, job, {"stt_operation": handle}):
                return False
            log.emit(
                "stt_started", session_id=sid, step=TASK_TRANSCRIBE, request_id=ctx.request_id,
                stt_operation=operation_name(handle),
            )  # fmt: skip
            return True

        async def enqueue(next_n: int, delay_s: float, name: str) -> None:
            ctx.enqueue(
                TaskPayload(kind="transcribe", uid=uid, sid=sid, n=next_n, key=name),
                delay_s,
            )

        chain = SttPollChain(
            stt, budget_s=limit, claim_start=claim_start, publish_handle=publish_handle,
            enqueue=enqueue, now=ctx.clock, poll_interval_s=STT_POLL_INTERVAL_S,
        )  # fmt: skip
        try:
            delivery = run_sync(chain.deliver(job, n, start))
        except SttEnqueueError as e:  # the queue's own error decides retry or fail
            assert e.__cause__ is not None
            raise e.__cause__ from None
        except AdapterError as e:
            raise _provider_error(e, ctx) from None

        if delivery.state in ("pending", "done"):
            log.emit(
                "stt_poll", session_id=sid, step=TASK_TRANSCRIBE, request_id=ctx.request_id,
                stt_operation=operation_name(rec.stt_operation), poll_n=n,
                elapsed_s=round((ctx.clock() - queued_at).total_seconds()),
                outcome="pending" if delivery.completion is None else "ready",
            )  # fmt: skip
        if delivery.state == "lost":  # cancelled or deleted meanwhile, or another delivery won
            ensure_active(ctx.db, blobs, uid, sid)
            return
        if delivery.state == "expired":
            raise PermanentError(ErrorCode.TRANSCRIPTION_FAILED)
        completion = delivery.completion
        if completion is None:  # started, recovering or pending: the next delivery is queued
            return

        transcript = completion.transcript
        sessions_docs.update_session(ctx.db, uid, sid, {"stt.run": completion.run.model_dump()})
        code = check_transcript(transcript)
        if code is not None:
            raise PermanentError(code)
        ensure_active(ctx.db, blobs, uid, sid)  # cancelled meanwhile: discard the result
        if code := coded_input_error(transcript, session.coded_span):
            raise PermanentError(code)
        clinician = inferred_clinician_speaker(transcript)  # None unless every turn has a role
        stored: dict[str, Any] = {"clinician_speaker": clinician}
        if clinician is None:
            metrics = MetricsCollector()
            detection = run_sync(detect_clinician(
                transcript.turns, llm=llm_factory(session), metrics=metrics,
                deadline=time.monotonic() + TASK_DEADLINE_S,
            ))  # fmt: skip
            ensure_active(ctx.db, blobs, uid, sid)  # cancelled meanwhile: store nothing
            stored = {
                "clinician_speaker": detection.speaker,
                "clinician_detection": {
                    "speaker": detection.speaker, "model": detection.model,
                    "metrics": metrics.snapshot(),
                },
            }
        sessions_docs.put_transcript(ctx.db, uid, sid, TRANSCRIPT_ID, transcript)
        try:  # the one write: roles, detection and `awaiting_input` commit together
            advance(ctx.db, uid, sid, to=SESSION_AWAITING_INPUT, step=None,
                    flags={"transcript_ready": True, "speaker_confirmed": True},
                    only_from=(SESSION_TRANSCRIBING,), extra_fields=stored)  # fmt: skip
        except ApiError:
            ensure_active(ctx.db, blobs, uid, sid)  # cancelled between check and write: stays so
            if sessions_docs.get_session(ctx.db, uid, sid).state not in AFTER_TRANSCRIBE:
                raise
            # a concurrent delivery of the same job (an earlier poll still running when a later
            # one was queued) committed the write first: finish like a redelivery
        finish(ctx)
        first_run_hook(ctx.db, ctx.queue, uid, sid)

    return transcribe
