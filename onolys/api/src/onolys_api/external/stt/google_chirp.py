"""Google Speech-to-Text v2 (Chirp 3) adapter.

`BatchRecognize` standard recognition, inline response, words only. The `google-cloud-speech`
package is imported lazily so `onolys_api.external.stt.types` works without it. Auth is
ADC; no keys in code. Real behaviour is proven by the live check, not by unit tests.
"""

import asyncio
import json
from datetime import timedelta
from typing import Any, Protocol

from onolys_engine import EngineError, InputError, SttRun

from onolys_api.external.stt.types import (
    AudioRef,
    SttAdapter,
    SttCompletion,
    SttParams,
    Word,
    finish_poll,
    log_submit,
)
from onolys_api.utils.constants import (
    CHIRP_ADAPTER_VERSION,
    STT_DEFAULT_LOCATION,
    STT_GLOBAL_ENDPOINT,
)

_MS = timedelta(milliseconds=1)


class SttProviderError(EngineError):
    """The provider reported a failed STT operation."""


def location_endpoint(location: str) -> str:
    """`us` -> `us-speech.googleapis.com`; `global` -> `speech.googleapis.com`."""
    return STT_GLOBAL_ENDPOINT if location == "global" else f"{location}-{STT_GLOBAL_ENDPOINT}"


def resolve_location(params: SttParams) -> tuple[str, str]:
    """Return (location, endpoint); an explicit `options.endpoint` wins over the derived one."""
    location = params.options.get("location") or STT_DEFAULT_LOCATION
    return location, params.options.get("endpoint") or location_endpoint(location)


def build_batch_request(audio: AudioRef, params: SttParams, project: str) -> dict:
    """Pure request builder (dict form accepted by `SpeechClient.batch_recognize`)."""
    if not audio.uri.startswith("gs://"):
        raise InputError(f"Chirp 3 batch needs a gs:// audio uri, got {audio.uri!r}")
    if params.diarization and not 1 <= params.speakers_min <= params.speakers_max:
        raise InputError(
            f"invalid speaker bounds min={params.speakers_min} max={params.speakers_max}"
        )
    location, _ = resolve_location(params)
    features: dict[str, Any] = {
        "enable_word_time_offsets": True,
        "enable_automatic_punctuation": True,
    }
    if params.diarization:
        features["diarization_config"] = {
            "min_speaker_count": params.speakers_min,
            "max_speaker_count": params.speakers_max,
        }
    return {
        "recognizer": f"projects/{project}/locations/{location}/recognizers/_",
        "config": {
            "auto_decoding_config": {},
            "model": params.model,
            "language_codes": ["auto" if params.language == "auto" else params.language],
            "features": features,
        },
        "files": [{"uri": audio.uri}],
        "recognition_output_config": {"inline_response_config": {}},
    }


class GoogleBackend(Protocol):
    """The narrow Speech API interface for starting and looking up a batch operation."""
    def submit(self, request: dict, endpoint: str) -> str:
        """Start BatchRecognize; return the long-running operation name."""

    def get(self, name: str, endpoint: str) -> Any | None:
        """Return the BatchRecognizeResponse, or None while the operation runs. Raises on error."""

    def project(self) -> str:
        """Find the cloud project used when the caller supplies no override."""
        ...


class _SdkBackend:
    """Real client; imports google lazily."""

    def _client(self, endpoint: str):
        """Load the optional Speech SDK and target the chosen regional or global endpoint."""
        try:
            from google.api_core.client_options import ClientOptions
            from google.cloud.speech_v2 import SpeechClient
        except ImportError as e:  # pragma: no cover - depends on the extra
            raise EngineError(
                "google-cloud-speech is not installed"
            ) from e
        return SpeechClient(client_options=ClientOptions(api_endpoint=endpoint))

    def project(self) -> str:
        """Take the project from application default credentials or require an override."""
        import google.auth

        _, project = google.auth.default()
        if not project:
            raise InputError("no Google project: set options.project or the ADC quota project")
        return project

    def submit(self, request: dict, endpoint: str) -> str:
        """Call batch recognition and keep the operation name for later reads."""
        return self._client(endpoint).batch_recognize(request=request).operation.name

    def get(self, name: str, endpoint: str) -> Any | None:
        """Read an operation's response when it finishes. Raise if it completed with an error."""
        from google.cloud.speech_v2 import BatchRecognizeResponse

        op = self._client(endpoint).get_operation({"name": name})
        if not op.done:
            return None
        if op.HasField("error"):
            raise SttProviderError(f"STT operation {name} failed: {op.error.message}")
        return BatchRecognizeResponse.deserialize(op.response.value)


def _ms(offset: Any) -> int:
    """Convert an SDK offset to whole milliseconds from either supported duration format."""
    if isinstance(offset, timedelta):
        return offset // _MS
    return int(offset.seconds * 1000 + offset.nanos // 1_000_000)  # protobuf Duration


def extract_words(response: Any) -> tuple[list[Word], str | None]:
    """Words (speaker labels, ms offsets) from a BatchRecognizeResponse; never invents any."""
    words: list[Word] = []
    detected: str | None = None
    for uri, file_result in response.results.items():
        err = getattr(file_result, "error", None)
        if err is not None and getattr(err, "code", 0):
            raise SttProviderError(f"STT failed for {uri}: {err.message}")
        for res in file_result.transcript.results:
            if not res.alternatives:
                continue
            detected = detected or (res.language_code or None)
            for w in res.alternatives[0].words:
                words.append(
                    Word(
                        text=w.word,
                        start_ms=_ms(w.start_offset),
                        end_ms=_ms(w.end_offset),
                        speaker=w.speaker_label or None,
                    )
                )
    _clamp_ends(words)
    return words, detected


def _clamp_ends(words: list[Word]) -> None:
    """Chirp sometimes returns end=0 (or end < start). That end is unknown: set it to None
    instead of inventing a time. Order is never changed."""
    for w in words:
        if w.end_ms is not None and w.end_ms < w.start_ms:
            w.end_ms = None


class GoogleChirp3(SttAdapter):
    """Turns Google batch recognition into the app's start-and-poll transcription flow."""
    def __init__(self, backend: GoogleBackend | None = None):
        self._backend = backend or _SdkBackend()

    async def start(self, audio: AudioRef, params: SttParams) -> str:
        """Submit the recording and log the opaque operation handle for tracing."""
        handle = await self._submit(audio, params)
        log_submit(handle, audio, params)
        return handle

    async def poll(self, handle: str) -> SttCompletion | None:
        """Normalize completed recognition into a transcript or yield None while Google works."""
        return finish_poll(handle, await self._fetch(handle))

    async def _submit(self, audio: AudioRef, params: SttParams) -> str:
        """Start a batch and save its operation name, endpoint, and request metadata as JSON."""
        location, endpoint = resolve_location(params)
        project = params.options.get("project") or await asyncio.to_thread(self._backend.project)
        request = build_batch_request(audio, params, project)
        name = await asyncio.to_thread(self._backend.submit, request, endpoint)
        return json.dumps(
            {
                "op": name,
                "endpoint": endpoint,
                "location": location,
                "model": params.model,
                "lang": params.language,
            }
        )

    async def _fetch(self, handle: str) -> tuple[list[Word], SttRun] | None:
        """Read the operation and pair any recognized words with provider and language details."""
        try:
            h = json.loads(handle)
            name, endpoint = h["op"], h["endpoint"]
        except (ValueError, KeyError, TypeError) as e:
            raise InputError(f"bad Google STT handle {handle!r}") from e
        response = await asyncio.to_thread(self._backend.get, name, endpoint)
        if response is None:
            return None
        words, detected = extract_words(response)
        run = SttRun(
            provider="google",
            model=h["model"],
            location=h.get("location"),
            language_requested=h["lang"],
            language_detected=detected,
            adapter_version=CHIRP_ADAPTER_VERSION,
        )
        return words, run
