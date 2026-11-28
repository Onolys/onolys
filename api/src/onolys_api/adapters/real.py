"""Real `Stt` adapter: a registry over the core STT adapters.

The provider is data: the worker passes the session's stored `stt.provider` in `SttParams`, and
this module looks the core adapter up by that key. There is no `if provider == ...` in worker
code. A new STT provider is one core adapter plus one `DEFAULT_REGISTRY` line (and its
`stt_providers.yaml` entry).

`poll(handle)` carries no provider, so `start` wraps the core handle as
`{"provider", "handle"}` JSON; `stt_operation` stores that string and `poll` routes on it.
The completion carries transcript.v1 and separate STT provenance unchanged.

An unknown provider raises core `ConfigError` (an `EngineError`): `error_map.to_public` maps it
to `internal_error`, not retryable, and the worker logs the class, never the message.
"""

import json
import time
from collections.abc import Callable, Mapping
from typing import Any

from onolys_engine import (
    CodedSpan,
    ConfigError,
    LLMConfig,
    MetricsCollector,
    RunOptions,
    RunRequest,
    SttRun,
    Transcript,
    make_client,
)

from onolys_api.adapters.base import EvaluationOutput, ProgressCb
from onolys_api.config import Settings
from onolys_api.engines import miti_engine
from onolys_api.transcription import AudioRef, SttAdapter, SttCompletion, SttParams
from onolys_api.transcription.fixture import FixtureStt
from onolys_api.transcription.google_chirp import GoogleChirp3
from onolys_api.voice import VoiceAdapter, VoiceParams, VoiceSession
from onolys_api.voice.fixture import FixtureVoice
from onolys_api.voice.gemini_live_vertex import GeminiLiveVertex

SttFactory = Callable[[], SttAdapter]

# provider key (stored on the session from stt_providers.yaml) -> core adapter factory.
# `google` is the value the packaged stt_providers.yaml writes for its Chirp 3 entry.
DEFAULT_REGISTRY: dict[str, SttFactory] = {
    "google_chirp": GoogleChirp3,
    "google": GoogleChirp3,
    "fixture": lambda: FixtureStt({}),
}


class RealStt:
    """Implements `adapters.base.Stt`."""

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


VoiceFactory = Callable[[], VoiceAdapter]

# `provider` value of voice_providers.yaml -> core voice adapter factory.
VOICE_REGISTRY: dict[str, VoiceFactory] = {
    "gemini_live_vertex": GeminiLiveVertex,
    "fixture": FixtureVoice,
}


class RealVoice:
    """Implements `adapters.base.Voice`: a registry over the core voice adapters."""

    def __init__(self, registry: Mapping[str, VoiceFactory] | None = None) -> None:
        self._registry = dict(VOICE_REGISTRY if registry is None else registry)
        self._cache: dict[str, VoiceAdapter] = {}

    async def open(self, params: VoiceParams) -> VoiceSession:
        if params.provider not in self._cache:
            factory = self._registry.get(params.provider)
            if factory is None:
                raise ConfigError("unknown voice provider")
            self._cache[params.provider] = factory()
        return await self._cache[params.provider].open(params)


RUN_DEADLINE_S = 8 * 60  # the whole evaluation; a shorter ctx.deadline (task budget) wins


def _llm_from_preset(preset: str | None) -> Any:
    return make_client(LLMConfig(preset=preset))


class RealEvaluation:
    """Run a loaded evaluation through the engine's typed public entry point."""

    # Trusted adapter contract: the job must not validate this result a second time.
    validates_output = True

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        llm_factory: Callable[[str | None], Any] | None = None,
    ) -> None:
        self._stub = settings is not None and settings.adapters == "stub" and llm_factory is None
        self._llm_factory = llm_factory or _llm_from_preset

    async def run(
        self,
        ctx: RunOptions,
        transcript: Transcript,
        speaker_map: dict[str, str],
        params: dict[str, Any],
        progress_cb: ProgressCb | None = None,
    ) -> EvaluationOutput:
        deadline = time.monotonic() + RUN_DEADLINE_S
        if ctx.deadline is not None:
            deadline = min(deadline, ctx.deadline)
        if ctx.metrics is None:
            ctx.metrics = MetricsCollector()
        if self._stub:
            from onolys_api.adapters.fixtures import fixture_client

            llm = fixture_client(params.get("preset"), params.get("stub_hint", "ok"))
        else:
            llm = self._llm_factory(params.get("preset"))
        request = RunRequest(
            transcript=transcript,
            speaker_map=dict(speaker_map),
            change_goal=params.get("change_goal"),
            language=params.get("language"),
            coded_span=(
                CodedSpan.model_validate(params["coded_span"])
                if params.get("coded_span") else None
            ),
            n_runs=params.get("n_runs") or 1,
            seed=params.get("seed"),
            preset=params.get("preset"),
            code_version=params.get("code_version"),
            stt_run=SttRun.model_validate(params["stt_run"]) if params.get("stt_run") else None,
        )
        out = await miti_engine().run(
            request,
            RunOptions(
                llm=llm, metrics=ctx.metrics, progress=progress_cb, deadline=deadline,
                request_id=ctx.request_id,
            ),
        )
        payload = out.model_dump(mode="json")
        return EvaluationOutput(
            report=payload["output"], artifacts=payload["artifacts"] or {},
            run_info=payload["run_info"],
        )
