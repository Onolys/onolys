"""STT word grouping, fixture provider, selection and registry.

The Chirp SDK implementation stays in google_chirp to keep its request/response
handling together; all callers select providers through this module.
"""

import asyncio
import hashlib
import json
from collections.abc import Callable, Mapping
from pathlib import Path

import yaml
from onolys_engine import ConfigError, InputError, Transcript, fixture_transcript

from onolys_api.constants import CONFIG_ROOT, MITI_EVALUATION
from onolys_api.constants import STT_DEFAULT_RESOURCE as DEFAULT_RESOURCE
from onolys_api.constants import STT_FILE_NAME as STT_FILE_NAME
from onolys_api.constants import STT_FIXTURE_VERSION as FIXTURE_ADAPTER_VERSION
from onolys_api.constants import STUB_FAIL_CODE as FAIL_CODE
from onolys_api.constants import STUB_FAIL_NO_SPEECH as FAIL_NO_SPEECH
from onolys_api.constants import STUB_FAIL_SPEAKERS as FAIL_SPEAKERS
from onolys_api.constants import STUB_FAIL_TIPS as FAIL_TIPS
from onolys_api.constants import STUB_FAIL_TRANSCRIPTION as FAIL_TRANSCRIPTION
from onolys_api.constants import STUB_HINT_KEY as STUB_HINT_KEY
from onolys_api.transcription import (
    AudioRef,
    SttAdapter,
    SttCompletion,
    SttParams,
    SttRun,
    Word,
    finish_poll,
    log_submit,
    words_to_turns,
)
from onolys_api.transcription.google_chirp import (
    GoogleBackend,
    GoogleChirp3,
    SttProviderError,
    build_batch_request,
    extract_words,
    location_endpoint,
    resolve_location,
)

__all__ = [
    "AudioRef", "DEFAULT_REGISTRY", "DEFAULT_RESOURCE", "FixtureStt",
    "GoogleBackend", "GoogleChirp3", "RealStt", "STT_FILE_NAME", "STUB_HINT_KEY",
    "SttProviderError", "build_batch_request", "extract_words", "load_stt_config",
    "locate_config_file", "location_endpoint", "resolve_location", "select_stt",
    "stub_hint", "transcribe", "uri_hash", "words_to_turns",
]


def uri_hash(uri: str) -> str:
    return hashlib.sha256(uri.encode("utf-8")).hexdigest()


def _dialogue(hint: str) -> list[Word]:
    if hint == "no_speech":
        return []
    words = []
    position = 0
    # Begin with the clinician, retaining the established S1 clinician label in previews.
    for turn in fixture_transcript(MITI_EVALUATION).turns[1:]:
        for token in turn.text.split():
            words.append(
                Word(
                    text=token,
                    start_ms=position,
                    end_ms=position + 400,
                    speaker="A" if hint == "one_speaker" else turn.speaker,
                )
            )
            position += 400
        position += 2500  # keep separate synthetic turns even in one-speaker failure mode
    return words


class FixtureStt(SttAdapter):
    def __init__(
        self, fixtures: dict[str, list[Word]] | None = None, *, polls_before_ready: int = 0
    ):
        """Replay URI-hashed word lists, or the packaged synthetic dialogue when omitted."""
        self._fixtures = fixtures
        self._polls_before_ready = polls_before_ready
        self._jobs: dict[str, tuple[list[Word], str, int, str]] = {}
        self.submits = 0
        self.started: list[tuple[AudioRef, SttParams]] = []

    async def start(self, audio: AudioRef, params: SttParams) -> str:
        handle = await self._submit(audio, params)
        log_submit(handle, audio, params)
        return handle

    async def poll(self, handle: str) -> SttCompletion | None:
        return finish_poll(handle, await self._fetch(handle))

    async def _submit(self, audio: AudioRef, params: SttParams) -> str:
        h = uri_hash(audio.uri)
        if self._fixtures is not None and h not in self._fixtures:
            raise InputError("no STT fixture for audio uri")
        hint = params.options.get("stub_hint", "ok") if self._fixtures is None else "ok"
        words = self._fixtures[h] if self._fixtures is not None else _dialogue(hint)
        self.submits += 1
        self.started.append((audio, params))
        # the same {"provider", "handle"} shape the real router stores
        handle = json.dumps({"provider": "fixture", "handle": f"fixture:{h}:{self.submits}"})
        self._jobs[handle] = (words, params.language, 0, hint)
        return handle

    async def _fetch(self, handle: str) -> tuple[list[Word], SttRun] | None:
        if handle not in self._jobs:
            raise InputError("unknown STT handle")
        words, lang, polls, hint = self._jobs[handle]
        if polls < self._polls_before_ready:
            self._jobs[handle] = (words, lang, polls + 1, hint)
            return None
        if hint == "transcription_failed":
            from onolys_api.errors import AdapterError

            raise AdapterError("transcription_failed")
        run = SttRun(
            provider="fixture",
            model="fixture",
            language_requested=lang,
            language_detected=(
                ("en" if lang == "auto" else lang) if self._fixtures is None else None
            ),
            adapter_version=FIXTURE_ADAPTER_VERSION,
        )
        return [w.model_copy() for w in words], run


def locate_config_file(
    name: str, default_resource: str, package: str, *, routes_file: str | Path | None = None
) -> Path:
    """Find provider config next to the supplied routes file, else use the packaged default."""
    if routes_file:
        candidate = Path(routes_file).parent / name
        if candidate.is_file():
            return candidate
    return CONFIG_ROOT.joinpath(*package.split(".")[1:], default_resource)


def load_stt_config(
    path: Path | None = None, *, routes_file: str | Path | None = None
) -> dict:
    source = path or locate_config_file(
        STT_FILE_NAME, DEFAULT_RESOURCE, "onolys_api.transcription", routes_file=routes_file
    )
    data = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
    if not isinstance(data.get("providers"), dict) or not data["providers"]:
        raise InputError("stt providers file has no `providers`")
    return data


def select_stt(
    preset_stt_key: str | None, language: str | None = None, *, config: dict | None = None,
    routes_file: str | Path | None = None,
) -> SttParams:
    cfg = config if config is not None else load_stt_config(routes_file=routes_file)
    lang = language or "auto"
    by_language = cfg.get("by_language") or {}
    key = preset_stt_key or by_language.get(lang) or cfg.get("default")
    if not key:
        raise InputError("no STT provider selected and no `default` configured")
    entry = cfg["providers"].get(key)
    if entry is None:
        raise InputError(f"unknown STT provider key {key!r}")
    fields = {k: v for k, v in entry.items() if k != "language"}
    return SttParams(**fields, language=lang)


def stub_hint(title: str | None) -> str:
    """Reduce a local failure marker to one non-sensitive fixture option."""
    for marker, hint in (
        (FAIL_NO_SPEECH, "no_speech"),
        (FAIL_SPEAKERS, "one_speaker"),
        (FAIL_TRANSCRIPTION, "transcription_failed"),
        (FAIL_CODE, "code"),
        (FAIL_TIPS, "tips"),
    ):
        if marker in (title or ""):
            return hint
    return "ok"


SttFactory = Callable[[], SttAdapter]

# provider key (stored on the session from stt_providers.yaml) -> core adapter factory.
# `google` is the value the packaged stt_providers.yaml writes for its Chirp 3 entry.
DEFAULT_REGISTRY: dict[str, SttFactory] = {
    "google_chirp": GoogleChirp3,
    "google": GoogleChirp3,
    "fixture": lambda: FixtureStt({}),
}


class RealStt:
    """Select the configured STT provider."""

    def __init__(self, registry: Mapping[str, SttFactory] | None = None) -> None:
        self._registry = dict(DEFAULT_REGISTRY if registry is None else registry)
        self._cache: dict[str, SttAdapter] = {}

    def _adapter(self, provider: str) -> SttAdapter:
        if provider not in self._cache:
            factory = self._registry.get(provider)
            if factory is None:
                raise ConfigError("unknown STT provider")
            self._cache[provider] = factory()
        return self._cache[provider]

    async def start(self, audio: AudioRef, params: SttParams) -> str:
        handle = await self._adapter(params.provider).start(audio, params)
        return json.dumps({"provider": params.provider, "handle": handle})

    async def poll(self, handle: str) -> SttCompletion | None:
        try:
            wrapped = json.loads(handle)
            provider, inner = wrapped["provider"], wrapped["handle"]
        except (ValueError, KeyError, TypeError):
            raise ConfigError("bad STT handle") from None
        return await self._adapter(provider).poll(inner)


async def transcribe(
    adapter,
    audio: AudioRef,
    params: SttParams,
    *,
    interval_s: float = 1.0,
    max_polls: int | None = None,
) -> Transcript:
    """Start, then poll until done."""
    handle = await adapter.start(audio, params)
    polls = 0
    while True:
        result = await adapter.poll(handle)
        if result is not None:
            return result.transcript
        polls += 1
        if max_polls is not None and polls >= max_polls:
            raise TimeoutError(f"STT job {handle!r} not finished after {polls} polls")
        await asyncio.sleep(interval_s)
