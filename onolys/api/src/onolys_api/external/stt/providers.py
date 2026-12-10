"""STT fixture provider, selection and registry (word grouping is in `transcription/__init__`).

The Chirp SDK implementation stays in google_chirp to keep its request/response
handling together; all callers select providers through this module.
"""

import hashlib
import json
from collections.abc import Callable, Mapping
from pathlib import Path

import yaml
from onolys_engine import ConfigError, InputError, SttRun, fixture_transcript

from onolys_api.external.stt.google_chirp import GoogleChirp3
from onolys_api.external.stt.types import (
    AudioRef,
    SttAdapter,
    SttCompletion,
    SttParams,
    Word,
    finish_poll,
    log_submit,
)
from onolys_api.utils.config import provider_config_path
from onolys_api.utils.constants import (
    MITI_EVALUATION,
    STT_FILE_NAME,
    STT_FIXTURE_VERSION,
    STUB_FAIL_CODE,
    STUB_FAIL_NO_SPEECH,
    STUB_FAIL_SPEAKERS,
    STUB_FAIL_TIPS,
    STUB_FAIL_TRANSCRIPTION,
    STUB_HINT_KEY,
)
from onolys_api.utils.error_codes import ErrorCode


def uri_hash(uri: str) -> str:
    """Use a stable SHA-256 digest as the lookup key for fixture recordings."""
    return hashlib.sha256(uri.encode("utf-8")).hexdigest()


def _dialogue(hint: str) -> list[Word]:
    """Make timed fixture words, with options to simulate no speech or a single speaker."""
    if hint == ErrorCode.NO_SPEECH.code:
        return []
    words = []
    position = 0
    # Begin with the clinician, retaining the fixture's S1 clinician label.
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
    """Replays timed fixture words with configurable waits before results are ready."""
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
        """Register a simulated job and emit the same submission event as a live provider."""
        handle = await self._submit(audio, params)
        log_submit(handle, audio, params)
        return handle

    async def poll(self, handle: str) -> SttCompletion | None:
        """Convert a ready fixture into the usual transcript result, or report it pending."""
        return finish_poll(handle, await self._fetch(handle))

    async def _submit(self, audio: AudioRef, params: SttParams) -> str:
        """Choose words by recording digest or scenario hint and save them under a new handle."""
        h = uri_hash(audio.uri)
        if self._fixtures is not None and h not in self._fixtures:
            raise InputError("no STT fixture for audio uri")
        hint = params.options.get(STUB_HINT_KEY, "ok") if self._fixtures is None else "ok"
        words = self._fixtures[h] if self._fixtures is not None else _dialogue(hint)
        self.submits += 1
        self.started.append((audio, params))
        # the same {"provider", "handle"} shape the real router stores
        handle = json.dumps({"provider": "fixture", "handle": f"fixture:{h}:{self.submits}"})
        self._jobs[handle] = (words, params.language, 0, hint)
        return handle

    async def _fetch(self, handle: str) -> tuple[list[Word], SttRun] | None:
        """Count pending checks before releasing a fresh copy of the scripted words or failing."""
        if handle not in self._jobs:
            raise InputError("unknown STT handle")
        words, lang, polls, hint = self._jobs[handle]
        if polls < self._polls_before_ready:
            self._jobs[handle] = (words, lang, polls + 1, hint)
            return None
        if hint == ErrorCode.TRANSCRIPTION_FAILED.code:
            from onolys_api.utils.errors import AdapterError

            raise AdapterError(ErrorCode.TRANSCRIPTION_FAILED)
        run = SttRun(
            provider="fixture",
            model="fixture",
            language_requested=lang,
            language_detected=(
                ("en" if lang == "auto" else lang) if self._fixtures is None else None
            ),
            adapter_version=STT_FIXTURE_VERSION,
        )
        return [w.model_copy() for w in words], run


def load_stt_config(
    path: Path | None = None, *, routes_file: str | Path | None = None
) -> dict:
    """Load the speech-to-text provider map from `stt_providers.yaml`."""
    source = path or provider_config_path(STT_FILE_NAME, routes_file)
    data = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
    if not isinstance(data.get("providers"), dict) or not data["providers"]:
        raise InputError("stt providers file has no `providers`")
    return data


def select_stt(
    preset_stt_key: str | None, language: str | None = None, *, config: dict | None = None,
    routes_file: str | Path | None = None,
) -> SttParams:
    """Prefer the preset's provider, then the requested language's, then the default."""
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
        (STUB_FAIL_NO_SPEECH, ErrorCode.NO_SPEECH.code),
        (STUB_FAIL_SPEAKERS, "one_speaker"),
        (STUB_FAIL_TRANSCRIPTION, ErrorCode.TRANSCRIPTION_FAILED.code),
        (STUB_FAIL_CODE, "code"),
        (STUB_FAIL_TIPS, "tips"),
    ):
        if marker in (title or ""):
            return hint
    return "ok"


SttFactory = Callable[[], SttAdapter]

# provider key (stored on the session from stt_providers.yaml) -> core adapter factory.
# `google` is the value the packaged stt_providers.yaml writes for its Chirp 3 entry.
DEFAULT_REGISTRY: dict[str, SttFactory] = {
    "google": GoogleChirp3,
    "fixture": lambda: FixtureStt({}),
}


class RealStt:
    """Select the configured STT provider."""

    def __init__(self, registry: Mapping[str, SttFactory] | None = None) -> None:
        self._registry = dict(DEFAULT_REGISTRY if registry is None else registry)
        self._cache: dict[str, SttAdapter] = {}

    def _adapter(self, provider: str) -> SttAdapter:
        """Instantiate a registered provider on first use and reuse it for later jobs."""
        if provider not in self._cache:
            factory = self._registry.get(provider)
            if factory is None:
                raise ConfigError("unknown STT provider")
            self._cache[provider] = factory()
        return self._cache[provider]

    async def start(self, audio: AudioRef, params: SttParams) -> str:
        """Pair the provider with its job handle so later checks reach the same adapter."""
        handle = await self._adapter(params.provider).start(audio, params)
        return json.dumps({"provider": params.provider, "handle": handle})

    async def poll(self, handle: str) -> SttCompletion | None:
        """Route a status check to the provider recorded in the saved handle."""
        try:
            wrapped = json.loads(handle)
            provider, inner = wrapped["provider"], wrapped["handle"]
        except (ValueError, KeyError, TypeError):
            raise ConfigError("bad STT handle") from None
        return await self._adapter(provider).poll(inner)
