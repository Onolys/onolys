"""Run evaluation and voice providers through their configured clients."""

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
from onolys_api.voice import VoiceAdapter, VoiceParams, VoiceSession
from onolys_api.voice.fixture import FixtureVoice
from onolys_api.voice.gemini_live_vertex import GeminiLiveVertex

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
