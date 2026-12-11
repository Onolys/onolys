"""Load MITI and run it through the same typed request for every provider mode."""

import os
import time
from collections.abc import Callable
from functools import cache
from typing import Any, Literal, Protocol

import yaml
from onolys_engine import (
    MODEL_KINDS,
    CodedSpan,
    Engine,
    InputError,
    InvalidCodedSpan,
    LLMConfig,
    LLMCreditsExhausted,
    LLMError,
    MetricsCollector,
    ProgressCb,
    Route,
    RunOptions,
    RunRequest,
    SessionTooLong,
    SttRun,
    Transcript,
    TranscriptTurn,
    check_coded_span,
    fixture_client,
    is_transient,
    make_client,
)
from pydantic import BaseModel, Field

from onolys_api.external.stt.providers import stub_hint
from onolys_api.tasks.errors import PermanentError
from onolys_api.utils.config import Settings, provider_config_path
from onolys_api.utils.constants import (
    CLINICIAN_DETECTION_CONFIG,
    CLINICIAN_DETECTION_TIER,
    ENV_PROD,
    ENV_STAGING,
    MITI_EVALUATION,
    STUB_HINT_KEY,
    TASK_DEADLINE_S,
    TEST_PRESET_PREFIX,
)
from onolys_api.utils.error_codes import ErrorCode

DetectionClient = tuple[Any, Literal[*MODEL_KINDS]]


class EvaluationOutput(BaseModel):
    """The evaluation engine's `EvaluationOutput`: the report JSON (incl. its `run_info`) plus
    run artifacts."""

    report: dict[str, Any]
    run_info: dict[str, Any]
    artifacts: dict[str, Any] = Field(default_factory=dict)  # code, tips


class Evaluation(Protocol):
    """Run the configured evaluation through the engine public entry point."""

    async def run(
        self,
        ctx: RunOptions,
        transcript: Transcript,
        speaker_map: dict[str, str],
        params: dict[str, Any],
        progress_cb: ProgressCb | None = None,
    ) -> EvaluationOutput:
        """`speaker_map = {"subject": <transcript speaker label>}`. `params` =
        {change_goal, coded_span, language, n_runs, preset, code_version}.
        Raises AdapterError when the run fails (coding failure)."""
        ...


@cache
def miti_engine() -> Engine:
    """Load the MITI pipeline and protocol once."""
    return Engine.load(MITI_EVALUATION)


def coded_input_error(transcript: Transcript, span: CodedSpan | None) -> ErrorCode | None:
    """Get the public failure code before reserving a run or calling a model."""
    try:
        miti_engine().check_input(transcript, span)
    except (InvalidCodedSpan, SessionTooLong) as exc:
        return ErrorCode(exc.code)
    return None


def coded_span_error(span: CodedSpan | None, audio_ms: int | None = None) -> ErrorCode | None:
    """Get the failure code for a span or recording the engine would reject, with no transcript.

    The engine's `check_coded_span` decides: a too-long time span or recording is
    `session_too_long`, a time span starting at or after the end of the recording is
    `invalid_coded_span`, and a turn span needs the transcript, so it passes here.
    """
    try:
        check_coded_span(span, audio_ms)
    except (InvalidCodedSpan, SessionTooLong) as exc:
        return ErrorCode(exc.code)
    return None


async def detect_clinician(
    turns: list[TranscriptTurn], *, llm: Any, model_kind: Literal[*MODEL_KINDS] = "chat",
    deadline: float | None = None,
) -> tuple[str, dict[str, Any]]:
    """Detect the clinician (no retry here); returns the speaker and the `clinician_detection`
    session-doc record (`speaker`, `model`, `metrics`). Transient provider errors and exhausted
    credits propagate for `classify`; every other failure becomes
    `PermanentError(ErrorCode.CLINICIAN_DETECTION_FAILED)`."""
    metrics = MetricsCollector()
    try:
        detection = await miti_engine().detect_clinician(
            turns, llm=llm, model_kind=model_kind, metrics=metrics, deadline=deadline
        )
    except (LLMError, InputError) as exc:
        if isinstance(exc, LLMCreditsExhausted) or is_transient(exc):
            raise
        raise PermanentError(ErrorCode.CLINICIAN_DETECTION_FAILED, exc=exc) from exc
    return detection.speaker, {
        "speaker": detection.speaker, "model": detection.model, "metrics": metrics.snapshot(),
    }


def _llm_from_preset(preset: str | None) -> Any:
    """Build the engine's model client using the selected routing configuration."""
    return make_client(LLMConfig(preset=preset))


def detection_llm(settings: Settings, preset: str | None, title: str | None) -> DetectionClient:
    """Use `clinician_detection.yaml` on hosted workers when the classifier key is available.
    Keep the preset route before key enrollment and for forced-failure presets."""
    if settings.adapters == "stub":
        return fixture_client(MITI_EVALUATION, stub_hint(title)), "chat"
    forced_failure = (preset or settings.default_preset).startswith(TEST_PRESET_PREFIX)
    if settings.env in (ENV_STAGING, ENV_PROD) and not forced_failure:
        path = provider_config_path(CLINICIAN_DETECTION_CONFIG, settings.routes_file)
        route = Route(**yaml.safe_load(path.read_text(encoding="utf-8")))
        key_env = route.api_key_env
        if key_env and os.environ.get(key_env, "").strip():
            return make_client(LLMConfig(routes={CLINICIAN_DETECTION_TIER: route})), "classifier"
    return _llm_from_preset(preset), "chat"


class RealEvaluation:
    """Run a loaded evaluation through the engine's typed public entry point."""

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
        """Submit MITI inputs with a bounded deadline and expose the report and diagnostics."""
        n_runs = params.get("n_runs")
        if type(n_runs) is not int or n_runs < 1:
            raise ValueError("n_runs must be a positive integer")
        deadline = time.monotonic() + TASK_DEADLINE_S
        if ctx.deadline is not None:
            deadline = min(deadline, ctx.deadline)
        if ctx.metrics is None:
            ctx.metrics = MetricsCollector()
        if self._stub:
            llm = fixture_client(MITI_EVALUATION, params.get(STUB_HINT_KEY, "ok"))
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
            n_runs=n_runs,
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
