"""The `validate` step: bytes in safely, one canonical format out.

Checks in order: object size, magic bytes, ffprobe (audio stream, no video, at least 1 s, at
most the STT provider's `max_audio_s`; an AI interview recording has its own, tighter ceiling),
then the coded portion: a recording (or time span) over the engine's 25-minute limit is
`session_too_long` and a time span starting past the end of the recording is
`invalid_coded_span`, both before any transcription is paid for.
A passing upload moves to `{uid}/{sid}/audio/original.{ext}`, is transcoded to
`canonical.flac` (16 kHz mono), the staged object is deleted, the recording doc is written,
and `transcribe` is enqueued. A file-check failure (`audio_unreadable`,
`audio_too_large`, `unsupported_audio`, `audio_too_long`, `interview_too_long`,
`session_too_long`, `invalid_coded_span`) is an UPLOAD
failure, the one case that deletes user data: `discard_upload_data()` removes the session's
audio, `discard_failed_upload` deletes the session doc and its subcollections and leaves a
data-free status stub (state `upload_failed`, the public code, 7 days).
The upload unit is refunded in the same transaction.
Every other failure, here or in a later step, keeps the user's data.
Idempotent: a redelivery after the move resumes from the original.
Logs carry codes only, never file names or content.
"""

import hashlib
import logging
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

from onolys_engine import CodedSpan

from onolys_api.audio.ffmpeg import AudioTools, ProbeResult, ToolError
from onolys_api.external.cloud_tasks.queue import TaskPayload
from onolys_api.external.firestore.store import ConflictError, NotFoundError
from onolys_api.external.gcs.blobs import BlobNotFoundError, BlobStore
from onolys_api.pipeline.engine import coded_span_error
from onolys_api.sessions import docs as sessions_docs
from onolys_api.sessions.deletion import discard_upload_data
from onolys_api.sessions.lifecycle import ensure_active as _ensure_active
from onolys_api.sessions.models import RecordingDoc
from onolys_api.sessions.state import advance
from onolys_api.tasks.errors import Cancelled, PermanentError, UploadFailedError
from onolys_api.tasks.handlers import Handler
from onolys_api.tasks.runner import TaskContext
from onolys_api.utils import log, paths
from onolys_api.utils.audio_formats import sniff
from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    AUDIO_CHECK_EVENT,
    AUDIO_CHECK_MISMATCH,
    AUDIO_CHECK_NO_INTERVIEW,
    AUDIO_CHECK_NO_RELAY_DURATION,
    AUDIO_CHECK_OK,
    AUDIO_HASH_CHUNK_BYTES,
    AUDIO_SNIFF_BYTES,
    CANONICAL_MIME,
    CANONICAL_TYPES,
    MAX_UPLOAD_BYTES,
    MIN_DURATION_S,
    SESSION_CANCELLED,
    SESSION_TRANSCRIBING,
    SESSION_VALIDATING,
    SHORT_INTERVIEW_WARNING,
    SHORT_RECORDING_S,
    SHORT_WARNING,
    UNKNOWN_DURATION_MARGIN_S,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.http import ClientInfo
from onolys_api.utils.paths import canonical_key, original_key, staging_key
from onolys_api.voice import docs as interview_docs
from onolys_api.voice.docs import InterviewDoc


def _r1(value: float | None) -> float | None:
    """Round a log measurement to tenths while preserving missing values."""
    return None if value is None else round(value, 1)


def log_interview_audio_check(
    *,
    session_id: str,
    interview_id: str,
    uploaded_s: float,
    relay_s: float | None,
    threshold_s: float,
    result: str,
    audio_format: str | None,
    probe: ProbeResult | None,
    session_client: ClientInfo | None,
    interview: InterviewDoc | None,
) -> None:
    """Emit the ONE `interview_audio_check` line of an interview-linked validation.
    The caller supplies `result` and `threshold_s`. A matching duration logs at INFO.
    All other results log at WARNING. Missing sources are omitted.
    Numbers are rounded to 0.1 s. Carries ids, numbers and build/format names only."""
    iv_client = interview.client if interview else None
    relay = interview.relay if interview else None

    def client(name: str) -> str | None:  # the interview's own value wins over the session's
        return getattr(iv_client, name, None) or getattr(session_client, name, None)

    up, rel = _r1(uploaded_s), _r1(relay_s)
    log.emit(
        AUDIO_CHECK_EVENT,
        logging.INFO if result == AUDIO_CHECK_OK else logging.WARNING,
        session_id=session_id,
        interview_id=interview_id,
        uploaded_s=up,
        relay_s=rel,
        diff_s=None if relay_s is None else _r1(abs(uploaded_s - relay_s)),
        threshold_s=_r1(threshold_s),
        result=result,
        relay_version=relay.relay_version if relay else None,
        relay_revision=relay.relay_revision if relay else None,
        web_version=client("web_version"),
        user_agent=client("user_agent"),
        recorder_mime=client("recorder_mime"),
        audio_engine=client("audio_engine"),
        audio_format=audio_format,
        audio_codec=probe.codec_name if probe else None,
        audio_streams=probe.audio_streams if probe else None,
    )


def _sha256(path: Path) -> str:
    """Hash the file in chunks so large recordings need little memory."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(AUDIO_HASH_CHUNK_BYTES), b""):
            h.update(chunk)
    return h.hexdigest()


def make_validate_handler(
    blobs: BlobStore,
    tools: AudioTools,
    max_audio_s: Callable[[str | None, str | None], float],
    settings: Settings,
) -> Handler:
    """`max_audio_s(provider, model)` gives the longest accepted audio for the session's STT.
    `settings` carries the AI interview bounds (`AI_MAX_SECONDS` + `AI_TOLERANCE_SECONDS`
    longest, `AI_MIN_SECONDS` shortest before a warning, `AI_MISMATCH_*` relay-match tolerance)
    used when the session has `interview_id`.
    """
    def ensure_active(ctx: TaskContext) -> None:
        _ensure_active(ctx.db, blobs, ctx.uid, ctx.sid)

    def reject_upload(ctx: TaskContext, code: ErrorCode) -> NoReturn:
        """A file-check failure: discard the upload (audio, session doc, subcollections)."""
        try:
            # The transactional discard refuses `cancelled`; purge only after it succeeds, so a
            # cancel racing this failure keeps the audio.
            discard_upload_data(ctx.db, blobs, ctx.uid, ctx.sid, code.code)
        except ConflictError:  # cancelled: keep everything
            raise Cancelled() from None
        raise UploadFailedError(code) from None

    def find_source(ctx: TaskContext, upload_id: str | None) -> tuple[str, bool] | None:
        """(key, already_moved): an original left by an earlier attempt, else the staged object.
        The validated original wins: a later PUT to the (still signed) staging URL must not
        replace audio that already passed."""
        for fmt in CANONICAL_TYPES:
            key = original_key(ctx.uid, ctx.sid, fmt)
            if blobs.exists(key):
                return key, True
        if upload_id:
            staged = staging_key(ctx.uid, ctx.sid, upload_id)
            if blobs.exists(staged):
                return staged, False
        return None

    def check_duration(
        ctx: TaskContext, seconds: float, limit: float, too_long: ErrorCode,
        coded_span: CodedSpan | None,
    ) -> int:
        """Reject invalid durations before paying for transcription and return the validated ms."""
        if seconds > limit:
            reject_upload(ctx, too_long)
        if seconds < MIN_DURATION_S:
            reject_upload(ctx, ErrorCode.AUDIO_UNREADABLE)
        duration_ms = round(seconds * 1000)
        if code := coded_span_error(coded_span, duration_ms):
            reject_upload(ctx, code)
        return duration_ms

    def _audio_matches_relay(
        ctx: TaskContext, session, seconds: float, fmt: str, probe: ProbeResult
    ) -> bool:
        """False only when the relay duration is known and the upload is
        further from it than `max(AI_MISMATCH_MIN_SECONDS, AI_MISMATCH_PCT % of relay)`. Logs the
        one `interview_audio_check` line; unknown relay duration or interview proceeds."""
        try:
            iv = interview_docs.get_interview(ctx.db, ctx.uid, session.interview_id)
        except NotFoundError:
            iv = None
        recorded = iv.duration_s if iv else None
        threshold = float(settings.ai_mismatch_min_seconds)
        if recorded is not None:
            threshold = max(threshold, settings.ai_mismatch_pct / 100 * recorded)
        if iv is None:
            result = AUDIO_CHECK_NO_INTERVIEW
        elif recorded is None:
            result = AUDIO_CHECK_NO_RELAY_DURATION
        else:
            matches_duration = abs(seconds - recorded) <= threshold
            result = AUDIO_CHECK_OK if matches_duration else AUDIO_CHECK_MISMATCH
        log_interview_audio_check(
            session_id=ctx.sid, interview_id=session.interview_id, uploaded_s=seconds,
            relay_s=recorded, threshold_s=threshold, result=result, audio_format=fmt,
            probe=probe, session_client=session.client, interview=iv,
        )  # fmt: skip
        return result != AUDIO_CHECK_MISMATCH

    def validate(ctx: TaskContext) -> None:
        uid, sid = ctx.uid, ctx.sid
        session = sessions_docs.get_session(ctx.db, uid, sid)
        if session.state == SESSION_CANCELLED:  # cancelled before delivery: keep the data
            raise Cancelled()
        if (
            session.state in (SESSION_VALIDATING, SESSION_TRANSCRIBING)
            and not session.has_final_change_goal
        ):
            raise PermanentError(
                ErrorCode.INTERNAL_ERROR, detail="missing final change goal at validation",
            )
        source = find_source(ctx, session.upload.upload_id if session.upload else None)
        if source is None:
            reject_upload(ctx, ErrorCode.AUDIO_UNREADABLE)
        src_key, moved = source
        stt = session.stt
        if stt is None:
            raise PermanentError(ErrorCode.INTERNAL_ERROR)
        limit = max_audio_s(stt.provider, stt.model)

        too_long = ErrorCode.AUDIO_TOO_LONG
        if session.interview_id:  # an AI interview recording: its own, tighter ceiling
            interview_limit = float(settings.ai_max_seconds + settings.ai_tolerance_seconds)
            if interview_limit <= limit:
                limit, too_long = interview_limit, ErrorCode.INTERVIEW_TOO_LONG

        size = blobs.size(src_key)
        if size is None:
            reject_upload(ctx, ErrorCode.AUDIO_UNREADABLE)
        if size > MAX_UPLOAD_BYTES:
            reject_upload(ctx, ErrorCode.AUDIO_TOO_LARGE)

        with tempfile.TemporaryDirectory(prefix="onolys-validate-") as tmp:
            local = Path(tmp) / "in.bin"
            flac = Path(tmp) / "canonical.flac"
            blobs.download_to(src_key, local)
            ctx.check_deadline()

            with local.open("rb") as f:
                fmt = sniff(f.read(AUDIO_SNIFF_BYTES))
            if fmt is None:
                reject_upload(ctx, ErrorCode.UNSUPPORTED_AUDIO)

            try:
                probe = tools.probe(local, fmt)
            except ToolError:
                reject_upload(ctx, ErrorCode.AUDIO_UNREADABLE)
            if probe.video_streams > 0:
                reject_upload(ctx, ErrorCode.UNSUPPORTED_AUDIO)
            if probe.audio_streams < 1:
                reject_upload(ctx, ErrorCode.AUDIO_UNREADABLE)
            seconds = probe.duration_s
            duration_ms = None
            if seconds is not None:
                duration_ms = check_duration(ctx, seconds, limit, too_long, session.coded_span)

            try:
                cap = None if seconds is not None else limit + UNKNOWN_DURATION_MARGIN_S
                tools.to_flac(local, flac, cap, fmt)
                if seconds is None:  # header carried no duration: measure the transcoded file
                    seconds = tools.probe(flac).duration_s
            except ToolError:
                reject_upload(ctx, ErrorCode.AUDIO_UNREADABLE)
            if seconds is None:
                reject_upload(ctx, ErrorCode.AUDIO_UNREADABLE)
            if duration_ms is None:
                duration_ms = check_duration(ctx, seconds, limit, too_long, session.coded_span)
            ctx.check_deadline()

            orig = original_key(uid, sid, fmt)
            digest, nbytes = _sha256(local), local.stat().st_size
            ensure_active(ctx)
            try:
                blobs.upload_from(canonical_key(uid, sid), flac, CANONICAL_MIME)
                # Publish the bytes we validated, hashed and transcoded, never a fresh copy of
                # the remote object: an overlapping signed PUT could have replaced it since the
                # download. The staged object is removed below (`delete_prefix`).
                if not moved or src_key != orig:  # else `local` IS the stored original already
                    blobs.upload_from(orig, local, CANONICAL_TYPES[fmt])
                    if moved:  # sniffed format differs from the earlier attempt's
                        blobs.delete(src_key)
            except BlobNotFoundError:
                ensure_active(ctx)  # the DELETE swept the staged object under us
                raise
            blobs.delete_prefix(paths.upload_prefix(uid, sid))  # late PUTs and stale-URL strays
            ensure_active(ctx)  # a DELETE during the writes above must not leave audio behind

        if session.interview_id:
            # a mismatch is OUR error: no upload discard, data kept, no retry
            if not _audio_matches_relay(ctx, session, seconds, fmt, probe):
                raise PermanentError(ErrorCode.INTERNAL_ERROR)
        sessions_docs.add_recording(ctx.db,
            uid,
            sid,
            "original",
            RecordingDoc(
                gcs_uri=blobs.uri(orig),
                size=nbytes,
                duration_ms=duration_ms,
                format=fmt,
                sha256=digest,
            ),
        )
        short = (
            (SHORT_INTERVIEW_WARNING, seconds < settings.ai_min_seconds)
            if session.interview_id
            else (SHORT_WARNING, seconds < SHORT_RECORDING_S)
        )
        if short[1] and short[0] not in session.warnings:
            sessions_docs.update_session(
                ctx.db, uid, sid, {"warnings": [*session.warnings, short[0]]}
            )
        if session.state == SESSION_VALIDATING:
            # The transcription estimate scales with audio length before advancing.
            sessions_docs.update_session(ctx.db,
                uid, sid, {}, status={"audio_s": round(seconds, 1)}
            )
            advance(ctx.db, uid, sid, to=SESSION_TRANSCRIBING, step="transcribe")
            log.emit(
                "upload_validated", status="done", session_id=sid, step="validate",
                audio_ms=duration_ms, audio_format=fmt,
            )  # fmt: skip
        ctx.enqueue(TaskPayload(kind="transcribe", uid=uid, sid=sid))

    return validate
