"""Provider-neutral STT types, word normalization and the canonical audio reference.

`SttRun` (the provenance model the report carries) is defined by the engine; re-exported here.
"""

from __future__ import annotations

import tempfile
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING

from onolys_engine import SttRun, Transcript, TranscriptTurn, log_event
from pydantic import BaseModel

from onolys_api.constants import CANONICAL_MIME, DEFAULT_MAX_DURATION_S
from onolys_api.constants import STT_MAX_GAP_MS as DEFAULT_MAX_GAP_MS
from onolys_api.data.paths import canonical_key

if TYPE_CHECKING:
    from onolys_api.data.blobs import BlobStore
    from onolys_api.data.models import RecordingDoc


class SttParams(BaseModel):
    provider: str
    model: str
    language: str = "auto"  # BCP-47 or "auto"
    diarization: bool = True
    speakers_min: int = 2
    speakers_max: int = 2
    options: dict = {}  # provider-only fields
    max_audio_s: float = DEFAULT_MAX_DURATION_S  # longest audio per call (Chirp 3 batch: 20 min)


class AudioRef(BaseModel):
    uri: str
    local_path_fn: Callable[[], Path] | None = None
    mime: str
    duration_ms: int | None = None


class Word(BaseModel):
    text: str
    start_ms: int
    end_ms: int | None  # None when the provider gave no valid end; never guessed
    speaker: str | None = None


class SttCompletion(BaseModel):
    """Completed STT result: portable transcript and separate provider provenance."""

    transcript: Transcript
    run: SttRun


class SttAdapter(ABC):
    """One STT provider: start a job, then poll it."""

    @abstractmethod
    async def start(self, audio: AudioRef, params: SttParams) -> str:
        """Begin transcription; return an opaque, JSON-serialisable handle."""

    @abstractmethod
    async def poll(self, handle: str) -> SttCompletion | None:
        """Return the completion, or None while still running."""


async def poll_stt(
    adapter: SttAdapter,
    handle: str,
    *,
    elapsed_s: float,
    budget_s: float,
    enqueue_next: Callable[[], Awaitable[None]],
) -> SttCompletion | None:
    """Queue the next delivery before polling; allow a final result at the time limit.

    The caller stores the handle and decides how pending results, expired budgets and
    provider or enqueue errors affect its own job. Exceptions propagate unchanged.
    """
    if elapsed_s < budget_s:
        await enqueue_next()
    return await adapter.poll(handle)


def canonical_audio_ref(blobs: BlobStore, uid: str, sid: str, recording: RecordingDoc) -> AudioRef:
    """The `AudioRef` STT receives: the canonical FLAC, never a browser format. `local_path_fn`
    downloads it to a temp file on first use (for adapters that need a local file)."""
    key = canonical_key(uid, sid)
    cache: list[Path] = []

    def local_path() -> Path:
        if not cache:
            dst = Path(tempfile.mkdtemp(prefix="onolys-stt-")) / "canonical.flac"
            blobs.download_to(key, dst)
            cache.append(dst)
        return cache[0]

    return AudioRef(
        uri=blobs.uri(key),
        local_path_fn=local_path,
        mime=CANONICAL_MIME,
        duration_ms=recording.duration_ms,
    )


def _turn_end(words: list[Word]) -> int | None:
    """Latest observed time in the turn; None when no word has a valid end."""
    ends = [w.end_ms for w in words if w.end_ms is not None]
    if not ends:
        return None
    return max(ends + [w.start_ms for w in words])


def _last_seen(word: Word) -> int:
    return max(word.start_ms, word.end_ms) if word.end_ms is not None else word.start_ms


def words_to_turns(words: list[Word], max_gap_ms: int = DEFAULT_MAX_GAP_MS) -> list[TranscriptTurn]:
    """Group words into turns: new turn on speaker change or a gap above `max_gap_ms`.

    Speaker labels are normalised to S1..Sn by first appearance.
    Missing provider labels use the explicit uncertainty marker `unknown`.
    """
    turns: list[TranscriptTurn] = []
    labels: dict[str, str] = {}
    cur: list[Word] = []

    def flush() -> None:
        if not cur:
            return
        raw = cur[0].speaker
        speaker = "unknown" if raw is None else labels.setdefault(raw, f"S{len(labels) + 1}")
        turns.append(
            TranscriptTurn(
                id=f"t{len(turns) + 1}",
                speaker=speaker,
                text=" ".join(w.text for w in cur),
                start_ms=cur[0].start_ms,
                end_ms=_turn_end(cur),
            )
        )
        cur.clear()

    # Register labels in order of first appearance even when turns flush later.
    for w in words:
        if w.speaker is not None:
            labels.setdefault(w.speaker, f"S{len(labels) + 1}")
        if cur and (w.speaker != cur[-1].speaker or w.start_ms - _last_seen(cur[-1]) > max_gap_ms):
            flush()
        cur.append(w)
    flush()
    return turns


def _audio_ms(words: list[Word]) -> int | None:
    return max((w.end_ms for w in words if w.end_ms is not None), default=None)


def log_submit(handle: str, audio: AudioRef, params: SttParams) -> None:
    log_event(
        "stt_submit",
        step="submit",
        stt_provider=params.provider,
        stt_model=params.model,
        language=params.language,
        audio_ms=audio.duration_ms,
        job_id=handle,
    )


def finish_poll(handle: str, got: tuple[list[Word], SttRun] | None) -> SttCompletion | None:
    """Turn a provider's fetched words into the completion (None while still running)."""
    if got is None:
        log_event("stt_poll", step="poll", status="running", job_id=handle)
        return None
    words, run = got
    turns = words_to_turns(words, DEFAULT_MAX_GAP_MS)
    log_event(
        "stt_done",
        step="done",
        status="done",
        job_id=handle,
        stt_provider=run.provider,
        stt_model=run.model,
        language=run.language_detected or run.language_requested,
        speakers=len({w.speaker for w in words if w.speaker is not None}),
        audio_ms=_audio_ms(words),
    )
    return SttCompletion(
        transcript=Transcript(
            turns=turns,
            # Undetected language stays unknown; never defaulted to English.
            language=run.language_detected
            or (None if run.language_requested == "auto" else run.language_requested),
            duration_ms=_audio_ms(words),
        ),
        run=run,
    )
