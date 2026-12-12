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

A finished transcript is checked and published. The worker dispatches detection if the
pipeline schedules it for these roles, or reserves scoring directly for a known clinician.
Logs carry codes and ids only, never transcript text.
"""

import asyncio
import json
import threading
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from typing import Any

from onolys_engine import CodedSpan, Transcript

from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.external.firestore.doc import utcnow
from onolys_api.external.firestore.store import Db, NotFoundError, in_transaction, owned
from onolys_api.external.gcs import blobs as large
from onolys_api.external.gcs.blobs import BlobStore
from onolys_api.external.stt.chain import SttEnqueueError, SttJob, SttPollChain
from onolys_api.external.stt.providers import stub_hint
from onolys_api.external.stt.types import AudioRef, SttAdapter, SttParams
from onolys_api.pipeline.engine import clinician_detection_engine
from onolys_api.pipeline.reservations import dispatch_first_run
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.lifecycle import ensure_active, transition_session
from onolys_api.sessions.models import RecordingDoc, StepRecord
from onolys_api.sessions.state import transition_plan
from onolys_api.tasks.errors import Cancelled, PermanentError, RetryableError, Superseded
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.runner import TaskContext
from onolys_api.utils import log, paths
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    CANONICAL_MIME,
    MAX_ATTEMPTS,
    SESSION_CANCELLED,
    SESSION_DETECTING,
    SESSION_RUNNING,
    SESSION_TRANSCRIBING,
    STT_MIN_SECOND_SPEAKER_SHARE,
    STT_POLL_INTERVAL_S,
    STUB_HINT_KEY,
    TASK_DETECT_CLINICIAN,
    TASK_DONE,
    TASK_TRANSCRIBE,
    TRANSCRIPT_ID,
    TRANSCRIPT_MIN_WORDS,
    TRANSCRIPTS_COLLECTION,
)
from onolys_api.utils.error_codes import RETRYABLE_CODES, ErrorCode
from onolys_api.utils.errors import AdapterError
from onolys_api.utils.transcript_input import inferred_clinician_speaker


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
    """Check that transcription found enough speech and separated the main speakers.

    `no_speech`: no turns or under 50 words. `speakers_not_separated`: fewer than 2 known
    speakers, or the second-largest speaker has under 10% of the words.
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
    *,
    settings: Settings,
    coded_input_error: Callable[[Transcript, CodedSpan | None], ErrorCode | None],
) -> Handler:
    """Bind the STT adapter and dispatch the appropriate handoff after transcript publication."""

    def handoff(ctx: TaskContext, clinician: str | None, detect: bool) -> None:
        if not detect:
            dispatch_first_run(ctx, settings.git_sha, clinician=clinician)
            return
        try:
            ctx.enqueue(TaskPayload(kind=TASK_DETECT_CLINICIAN, uid=ctx.uid, sid=ctx.sid))
        except Exception as exc:
            raise RetryableError(ErrorCode.UPSTREAM_UNAVAILABLE, exc=exc) from exc

    def transcribe(ctx: TaskContext) -> None:
        uid, sid = ctx.uid, ctx.sid
        session = sessions_docs.get_session(ctx.db, uid, sid)
        if session.state == SESSION_CANCELLED:
            raise Cancelled()
        if session.state == SESSION_RUNNING and session.first_run_id:
            dispatch_first_run(ctx, settings.git_sha)
            return
        if session.state == SESSION_DETECTING:
            # The transcript commit already chose detection. Its handler checks the current policy.
            if session.transcript_ready:
                handoff(ctx, None, detect=True)
            return
        if session.state != SESSION_TRANSCRIBING:
            return
        if not session.has_final_change_goal:
            raise PermanentError(
                ErrorCode.INTERNAL_ERROR, detail="missing final change goal at transcription",
            )
        if session.transcript_ready:
            # A transcript published while still transcribing committed to direct scoring.
            doc = sessions_docs.get_transcript(ctx.db, uid, sid, TRANSCRIPT_ID)
            assert doc.transcript is not None
            clinician = inferred_clinician_speaker(doc.transcript)
            dispatch_first_run(ctx, settings.git_sha, clinician=clinician)
            return
        rec = session.steps.get(TASK_TRANSCRIBE) or StepRecord()
        if rec.status == TASK_DONE:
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
        code = check_transcript(transcript) or coded_input_error(transcript, session.coded_span)
        if code is not None:
            raise PermanentError(code)
        ensure_active(ctx.db, blobs, uid, sid)
        clinician = inferred_clinician_speaker(transcript)
        detect = clinician_detection_engine().should_detect_clinician(clinician)
        if not detect and clinician is None:
            raise PermanentError(
                ErrorCode.CLINICIAN_DETECTION_FAILED,
                detail="clinician detection is disabled and no clinician was assigned",
            )
        tdoc = sessions_docs.prepare_transcript(ctx.db, uid, sid, transcript, session.language)

        def require_transcribing(current) -> None:
            if current.state == SESSION_CANCELLED:
                raise Cancelled()
            if current.state != SESSION_TRANSCRIBING or current.transcript_ready:
                raise Superseded()

        try:
            transition_session(
                ctx.db, uid, sid,
                transition_plan(
                    to=SESSION_DETECTING if detect else None,
                    step=TASK_DETECT_CLINICIAN if detect else TASK_TRANSCRIBE,
                    flags={"transcript_ready": True}, guard=require_transcribing,
                    extra_fields={
                        "stt.run": completion.run.model_dump(),
                        f"steps.{TASK_TRANSCRIBE}.status": TASK_DONE,
                        f"steps.{TASK_TRANSCRIBE}.ended": ctx.clock(),
                        f"steps.{TASK_TRANSCRIBE}.error": None,
                    },
                ),
                children=((paths.relative_child(TRANSCRIPTS_COLLECTION, TRANSCRIPT_ID),
                           tdoc.to_store(), False),),
            )  # fmt: skip
        except (Cancelled, NotFoundError, Superseded):
            large.drop(blobs, tdoc.pointer)
            raise
        handoff(ctx, clinician, detect)

    return transcribe
