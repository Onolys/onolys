"""The `transcribe` and `transcribe-poll` steps.

`transcribe` calls `Stt.start` once, stores the handle as `steps.transcribe.stt_operation` (with
`stt_started`), releases its claim and enqueues the first delayed poll. A retry or redelivery
finds `stt_operation` and only resumes polling: it never re-submits. (A crash between `start`
returning and the handle being stored can still submit twice: the provider API offers no
idempotency key.) Each poll task asks `Stt.poll` once; no result re-enqueues the next poll
(`{sid}-poll-{n}`, ~15 s apart) until the cap, then `transcription_failed`. The cap is
`clamp(factor x audio duration, min, max)` (settings, default 3x, 300 s..1200 s), stored on the
step as `stt_limit_s`. The next poll is queued BEFORE the provider is asked, so a poll that dies
(or whose retries run out) cannot break the chain; a failed enqueue fails the request (5xx, Cloud
Tasks retries the same poll; terminal `transcription_failed` on the last attempt). A chain that
still stops is failed lazily on read (`sessions/sweep.py`).

A finished transcript is checked (`no_speech`, `speakers_not_separated`), stored (pointer when
over 500 KB, by the db), and the session moves to `awaiting_input` with `transcript_ready`.
Logs carry codes and ids only, never transcript text.
"""

import asyncio
import json
import threading
from collections import Counter
from collections.abc import Callable
from typing import Any

from onolys_engine import Transcript

from onolys_api import logs
from onolys_api.config import Settings
from onolys_api.constants import MAX_ATTEMPTS, TRANSCRIPT_ID
from onolys_api.constants import STT_MIN_SECOND_SPEAKER_SHARE as MIN_SECOND_SPEAKER_SHARE
from onolys_api.constants import STT_POLL_INTERVAL_S as POLL_INTERVAL_S
from onolys_api.constants import STT_TIME_LIMIT_S as STT_TIME_LIMIT_S
from onolys_api.constants import TRANSCRIPT_MIN_WORDS as MIN_WORDS
from onolys_api.data import docs as data_docs
from onolys_api.data.blobs import BlobStore
from onolys_api.data.store import Db
from onolys_api.errors import AdapterError
from onolys_api.tasks.errors import RETRYABLE_CODES, Cancelled, PermanentError, RetryableError
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.queue import TaskPayload, TaskQueue
from onolys_api.tasks.runner import TaskContext
from onolys_api.transcription import SttAdapter, SttParams, canonical_audio_ref
from onolys_api.transcription.providers import stub_hint

STEP = "transcribe"

FirstRunHook = Callable[[Db, TaskQueue, str, str], None]


def _run(coro) -> Any:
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
    if e.code in RETRYABLE_CODES and ctx.attempt < MAX_ATTEMPTS:
        return RetryableError(e.code)
    return PermanentError("transcription_failed")


def check_transcript(transcript: Transcript) -> str | None:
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
    if not transcript.turns or total < MIN_WORDS:
        return "no_speech"
    ranked = [n for _, n in per_speaker.most_common()]
    if len(ranked) < 2 or ranked[1] < MIN_SECOND_SPEAKER_SHARE * total:
        return "speakers_not_separated"
    return None


def operation_name(handle: Any) -> str | None:
    """The provider operation name inside a stored STT handle (ids only, never text).

    The real router stores `{"provider", "handle"}` JSON, where `handle` is the Chirp operation
    name; fakes store a bare string.
    """
    if handle is None:
        return None
    if isinstance(handle, str):
        try:
            inner = json.loads(handle)
        except ValueError:
            return handle
        if isinstance(inner, dict) and isinstance(inner.get("handle"), str):
            return inner["handle"]
    return str(handle)


def stt_cap_s(audio_s: float | None, settings: Settings) -> float:
    """The poll cap for a recording: `clamp(factor x duration, min, max)`; the maximum when the
    duration is unknown."""
    s = settings
    if audio_s is None:
        return s.stt_time_limit_s
    return min(s.stt_time_limit_s, max(s.stt_cap_min_s, s.stt_cap_factor * audio_s))


def _poll_payload(ctx: TaskContext, n: int) -> TaskPayload:
    return TaskPayload(
        kind="transcribe-poll", uid=ctx.uid, sid=ctx.sid, n=n, retry=ctx.payload.retry
    )


def make_transcribe_handler(
    blobs: BlobStore, stt: SttAdapter, *, settings: Settings, ensure_active: Callable
) -> Handler:
    """Register with `HandlerSpec(fn, step="transcribe", complete=False)`: the step is marked
    `done` by the poll that finishes it."""

    def transcribe(ctx: TaskContext) -> None:
        uid, sid = ctx.uid, ctx.sid
        session = data_docs.get_session(ctx.db, uid, sid)
        if session.state == "cancelled":
            raise Cancelled()
        if session.state != "transcribing":
            return
        rec = session.steps.get(STEP)
        if rec is None or rec.stt_operation is None:
            recs = data_docs.list_recordings(ctx.db, uid, sid)
            if not recs or session.stt is None:
                raise PermanentError("internal_error")
            audio = canonical_audio_ref(blobs, uid, sid, recs[0])
            params = SttParams(
                provider=session.stt.provider,
                model=session.stt.model,
                language=session.stt.language or session.language,
                options=(
                    {"stub_hint": stub_hint(session.title)} if settings.adapters == "stub" else {}
                ),
            )
            try:
                handle = _run(stt.start(audio, params))
            except AdapterError as e:
                raise _provider_error(e, ctx) from None
            ensure_active(ctx.db, blobs, uid, sid)  # cancelled meanwhile: ignore the operation
            started = ctx.clock()
            ms = recs[0].duration_ms
            limit = stt_cap_s(None if ms is None else ms / 1000, settings)
            data_docs.update_session(ctx.db,
                uid, sid,
                {f"steps.{STEP}.stt_operation": handle, f"steps.{STEP}.stt_started": started,
                 f"steps.{STEP}.stt_limit_s": limit},
            )  # fmt: skip
            logs.emit(
                "stt_started", session_id=sid, step=STEP, request_id=ctx.request_id,
                stt_operation=operation_name(handle), stt_started=started.isoformat(),
            )  # fmt: skip
        # release the claim: a redelivery resumes polling instead of waiting out the lease
        data_docs.update_session(ctx.db, uid, sid, {f"steps.{STEP}.status": "pending"})
        ctx.enqueue(_poll_payload(ctx, 1), POLL_INTERVAL_S)  # deduped by name on a resume

    return transcribe


def make_poll_handler(
    blobs: BlobStore,
    stt: SttAdapter,
    first_run_hook: FirstRunHook,
    *,
    settings: Settings,
    ensure_active: Callable,
    advance: Callable,
) -> Handler:
    """Register with `HandlerSpec(fn, step="transcribe", claim=False)`: the step record belongs
    to `transcribe`; a failure here is recorded on it. The caller supplies lifecycle hooks
    and the first-run gate bound to its settings (cap, code version)."""

    def finish(ctx: TaskContext) -> None:
        data_docs.update_session(ctx.db,
            ctx.uid, ctx.sid,
            {f"steps.{STEP}.status": "done", f"steps.{STEP}.ended": ctx.clock(),
             f"steps.{STEP}.error": None},
        )  # fmt: skip

    def poll(ctx: TaskContext) -> None:
        uid, sid = ctx.uid, ctx.sid
        session = data_docs.get_session(ctx.db, uid, sid)
        if session.state == "cancelled":
            raise Cancelled()
        rec = session.steps.get(STEP)
        if rec is None or rec.status in ("done", "failed"):
            return
        if session.state == "awaiting_input":  # advanced earlier, crashed before the rest
            finish(ctx)
            first_run_hook(ctx.db, ctx.queue, uid, sid)
            return
        if session.state != "transcribing":
            return
        if rec.stt_operation is None:
            raise PermanentError("internal_error")

        n = ctx.payload.n or 1
        limit = rec.stt_limit_s or settings.stt_time_limit_s
        started = rec.stt_started or ctx.clock()
        elapsed = (ctx.clock() - started).total_seconds()
        if elapsed < limit:
            # queue the next poll first: it survives this poll dying or running out of attempts.
            # A failure here propagates (5xx, Cloud Tasks retries this same poll; terminal on the
            # last attempt) and a retry re-enqueues the same name (deduped), never a second chain.
            ctx.enqueue(_poll_payload(ctx, n + 1), POLL_INTERVAL_S)

        try:
            completion = _run(stt.poll(rec.stt_operation))
        except AdapterError as e:
            raise _provider_error(e, ctx) from None

        logs.emit(
            "stt_poll", session_id=sid, step=STEP, request_id=ctx.request_id,
            stt_operation=operation_name(rec.stt_operation), poll_n=n,
            elapsed_s=round(elapsed), outcome="pending" if completion is None else "ready",
        )  # fmt: skip
        if completion is None:
            if elapsed >= limit:
                raise PermanentError("transcription_failed")
            return

        transcript = completion.transcript
        data_docs.update_session(ctx.db, uid, sid, {"stt.run": completion.run.model_dump()})
        code = check_transcript(transcript)
        if code is not None:
            raise PermanentError(code)
        ensure_active(ctx.db, blobs, uid, sid)  # cancelled meanwhile: discard the result
        data_docs.put_transcript(ctx.db, uid, sid, TRANSCRIPT_ID, transcript)
        advance(ctx.db, uid, sid, to="awaiting_input", step=None,
                flags={"transcript_ready": True})  # fmt: skip
        finish(ctx)
        first_run_hook(ctx.db, ctx.queue, uid, sid)

    return poll
