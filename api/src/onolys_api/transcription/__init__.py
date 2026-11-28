"""Provider-neutral STT interface types, upload parsers and the STT adapters.

`SttRun` (the provenance model the report carries) is defined by the engine; re-exported here.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from onolys_engine import SttRun, Transcript
from pydantic import BaseModel

from onolys_api.constants import CANONICAL_MIME, DEFAULT_MAX_DURATION_S
from onolys_api.data.paths import canonical_key

if TYPE_CHECKING:
    from onolys_api.data.models import RecordingDoc
    from onolys_api.storage.base import BlobStore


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


class SttAdapter(Protocol):
    async def start(self, audio: AudioRef, params: SttParams) -> str:
        """Begin transcription; return an opaque, JSON-serialisable handle."""
        ...

    async def poll(self, handle: str) -> SttCompletion | None:
        """Return the completion, or None while still running."""
        ...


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
