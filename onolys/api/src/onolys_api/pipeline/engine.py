"""Load MITI and run it through the same typed request for every provider mode."""

import time
from collections.abc import Callable
from functools import cache
from typing import Any, Protocol

from onolys_engine import (
    MITI_MAX_CODED_MINUTES,
    CodedSpan,
    Engine,
    InvalidCodedSpan,
    LLMConfig,
    MetricsCollector,
    ProgressCb,
    RunOptions,
    RunRequest,
    SessionTooLong,
    SttRun,
    Transcript,
    fixture_client,
    make_client,
)
from pydantic import BaseModel, Field

from onolys_api.utils.config import Settings
from onolys_api.utils.constants import (
    MITI_EVALUATION,
    MS_PER_MINUTE,
    STUB_HINT_KEY,
    TASK_DEADLINE_S,
)
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import ApiError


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

    A time span longer than the coded limit, or no span over a recording longer than it, is
    `session_too_long`. A time span that starts at or after the end of the recording selects
    nothing, so it is `invalid_coded_span`. A span that merely overhangs the end passes, as it
    does in the engine. A turn span needs the transcript, so it always passes here. The limit is
    the engine's, measured like the engine measures it (a time span is `end_ms - start_ms`).
    """
    limit_ms = MITI_MAX_CODED_MINUTES * MS_PER_MINUTE
    if span is None:
        length_ms = audio_ms
    elif span.start_ms is not None:
        if audio_ms is not None and span.start_ms >= audio_ms:
            return ErrorCode.INVALID_CODED_SPAN
        length_ms = span.end_ms - span.start_ms
    else:
        return None
    return ErrorCode.SESSION_TOO_LONG if length_ms is not None and length_ms > limit_ms else None


def validate_coded_input(transcript: Transcript, span: CodedSpan | None) -> None:
    """Raise a public 422 when the requested transcript selection cannot be scored."""
    if code := coded_input_error(transcript, span):
        raise ApiError.of(422, code)


def _llm_from_preset(preset: str | None) -> Any:
    """Build the engine's model client using the selected routing configuration."""
    return make_client(LLMConfig(preset=preset))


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
