"""`Engine`: one loaded pipeline that can run a request."""

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from ..llm import LLMClient, MetricsCollector
from ..scoring.provenance import RunUsage, usage_of
from ..scoring.result import CodedSpan
from ..steps.code.part_prompt import load_part_fewshot
from ..utils.constants import (
    DEFAULT_TIER,
    DETECT_CLINICIAN_STEP,
    EVALUATIONS_DIR,
    MODEL_KINDS,
    PIPELINE_FILE,
    PIPELINES_DIR,
    ROLE_OTHER,
    ROLE_SUBJECT,
)
from ..utils.errors import ConfigError, InputError, OutputInvalid
from ..utils.validate import build_feedback, validate_output
from .allowed_pipelines import AllowedPipeline
from .clinician_detection import ClinicianDetection, detection_needed, detection_speakers
from .loader import (
    LineComparison,
    Pipeline,
    calls_of,
    coder_call,
    load_pipeline,
)
from .protocol import load_protocol
from .request import ProtocolInfo, RunOptions, RunRequest
from .runner import StepCall, run_entries
from .state import RoleTurn, RunCtx, State
from .transcript_v1 import Transcript, TranscriptTurn


class EngineRunInfo(BaseModel):
    """The run's usage and engine name, plus whatever the pipeline recorded."""

    model_config = ConfigDict(extra="allow")

    engine: str
    usage: RunUsage
    validation: dict[str, int] | None = None


class EngineResult(BaseModel):
    """The validated output and artifacts, with usage including any retried attempts."""
    output: dict
    artifacts: Any = None
    run_info: EngineRunInfo


class Engine:
    """A loaded pipeline that applies a configured sequence of steps to a transcript."""
    def __init__(
        self, folder: Path, pipeline: Pipeline, protocol: ProtocolInfo | None, *,
        part_fewshot: str | None = None,
    ):
        self.folder, self.pipeline, self._protocol = folder, pipeline, protocol
        self._part_fewshot = part_fewshot

    @classmethod
    def load(cls, evaluation: str | Path) -> "Engine":
        """Load a `pipeline.yaml` from `config/evaluations/`, `config/pipelines/`, or a path."""
        path = Path(evaluation)
        bundled = (root / path for root in (EVALUATIONS_DIR, PIPELINES_DIR))
        folder = next((candidate for candidate in bundled if candidate.is_dir()), path)
        if not folder.is_dir():
            raise InputError(f"unknown evaluation {str(evaluation)!r}")
        pipeline = load_pipeline(folder)
        protocol = load_protocol(pipeline.protocol) if pipeline.protocol else None
        part_fewshot = None
        coder = coder_call(pipeline.entries)
        resolved = pipeline.allowed_pipeline
        if resolved is not None and resolved.match.segment == "parts" and coder:
            if "fewshot" in coder.with_:  # a coder that reads protocol examples gets part ones
                if protocol is None:
                    raise ConfigError(f"{coder.step.name} in part mode requires a protocol")
                part_fewshot = load_part_fewshot(protocol.data, coder.with_["fewshot"])
        return cls(folder, pipeline, protocol, part_fewshot=part_fewshot)

    @staticmethod
    def evaluations() -> list[str]:
        """List bundled evaluation folders that contain a pipeline in alphabetical order."""
        return sorted(p.name for p in EVALUATIONS_DIR.iterdir() if (p / PIPELINE_FILE).is_file())

    @property
    def line_comparison(self) -> LineComparison:
        """Whether line comparisons can use quotes alone, quotes with reasons, or neither."""
        return self.pipeline.line_comparison

    @property
    def allowed_pipeline(self) -> AllowedPipeline | None:
        """The matched allowed pipeline, or None for an evaluation without a coder."""
        resolved = self.pipeline.allowed_pipeline
        return resolved.match if resolved is not None else None

    @property
    def requires_change_goal(self) -> bool:
        """Whether a run without a change goal is rejected (a step of the pipeline requires it)."""
        return any(call.step.requires_change_goal for call in calls_of(self.pipeline.entries))

    @property
    def tips_show(self) -> int | None:
        """How many tips the product displays (the tips step's `show`), None without a tips step."""
        calls = calls_of(self.pipeline.entries)
        return next((c.with_["show"] for c in calls if "show" in c.with_), None)

    def output_schema(self) -> dict | None:
        """Load the pipeline's output schema, typically `report.schema.json`."""
        if self.pipeline.output_schema is None:
            return None
        return json.loads((self.folder / self.pipeline.output_schema).read_text(encoding="utf-8"))

    def protocol(self) -> ProtocolInfo:
        """Read the loaded scoring rules or raise if the evaluation has none."""
        if self._protocol is None:
            raise ConfigError("this evaluation has no protocol")
        return self._protocol

    def _state(self, request: RunRequest, options: RunOptions, metrics) -> State:
        """Initialize a fresh attempt with all transcript turns marked as other."""
        ctx = RunCtx(
            llm=options.llm, metrics=metrics, request_id=options.request_id,
            deadline=options.deadline, feedback=options.feedback,
            protocol=self._protocol, folder=self.folder, model=request.model or DEFAULT_TIER,
            allowed_pipeline=self.allowed_pipeline, part_fewshot=self._part_fewshot,
        )
        return State(
            request=request, transcript=request.transcript, ctx=ctx,
            turns=[RoleTurn(t, ROLE_OTHER) for t in request.transcript.turns],
        )

    def check_input(
        self, transcript: Transcript, coded_span: CodedSpan | None, *,
        speaker_map: dict[str, str] | None = None, change_goal: str | None = None,
    ) -> list[TranscriptTurn]:
        """Run the pipeline's input checks and return the selected turns before any model call.

        Supply a speaker map and change goal to also check readiness for MITI coding."""
        request = RunRequest(
            transcript=transcript, coded_span=coded_span,
            speaker_map=speaker_map or {}, change_goal=change_goal,
        )
        state = self._state(request, RunOptions(), None)
        for entry in self.pipeline.entries:
            if (
                isinstance(entry, StepCall) and entry.step.early
                and (request.speaker_map.get(ROLE_SUBJECT) or not entry.step.known_roles)
            ):
                state = entry.step.fn(state, **entry.with_)
        return [rt.turn for rt in state.turns]

    detection_speakers = staticmethod(detection_speakers)

    def _clinician_detection_call(self) -> StepCall | None:
        """Find the registered detector in this pipeline's entries."""
        return next(
            (
                call for call in calls_of(self.pipeline.entries)
                if call.step.name == DETECT_CLINICIAN_STEP
            ),
            None,
        )

    @property
    def clinician_detection_model(self) -> str | None:
        """Return the model configured for clinician detection, if the pipeline declares it."""
        call = self._clinician_detection_call()
        return call.with_["model"] if call else None

    def should_detect_clinician(self, clinician: str | None) -> bool:
        """Check the configured detection policy against the current role assignment."""
        call = self._clinician_detection_call()
        return call is not None and detection_needed(clinician, call.with_["when"])

    async def detect_clinician(
        self, turns: list[TranscriptTurn], *, llm: LLMClient, model: str | None = None,
        model_kind: Literal[*MODEL_KINDS] | None = None,
        metrics: MetricsCollector | None = None, deadline: float | None = None,
    ) -> ClinicianDetection:
        """Run just the declared detector, optionally with a pinned Eval model."""
        call = self._clinician_detection_call()
        if call is None:
            raise ConfigError(
                f"pipeline {self.folder.name!r} does not declare clinician detection"
            )

        settings = dict(call.with_)
        if model is not None:
            settings["model"] = model
        if model_kind is not None:
            settings["model_kind"] = model_kind
        state = self._state(
            RunRequest(transcript=Transcript(turns=turns)),
            RunOptions(llm=llm, deadline=deadline), metrics,
        )
        state = await run_entries([replace(call, with_=settings)], state)
        if state.clinician_detection is None:
            raise ConfigError(f"pipeline {self.folder.name!r} did not return a clinician detection")
        return state.clinician_detection

    async def run(self, request: RunRequest, options: RunOptions | None = None) -> EngineResult:
        """Execute the evaluation within the caller's deadline when one is supplied."""
        options = options or RunOptions()
        if options.deadline is None:
            return await self._run(request, options)
        remaining = options.deadline - asyncio.get_running_loop().time()
        async with asyncio.timeout(max(remaining, 0)):
            return await self._run(request, options)

    async def _run(self, request: RunRequest, options: RunOptions) -> EngineResult:
        """Retry schema violations with sanitized feedback and total usage across attempts."""
        if self.pipeline.n_runs is not None:
            request = request.model_copy(update={"n_runs": self.pipeline.n_runs})
        metrics = options.metrics if options.metrics is not None else MetricsCollector()
        first_record = len(metrics.records)  # a caller may keep the collector across runs
        schema = self.output_schema()
        tries = 1 + self.pipeline.output_retry
        for attempt in range(1, tries + 1):
            state = self._state(request, options, metrics)
            state = await run_entries(self.pipeline.entries, state, options.progress)
            issues = validate_output(state.report, schema) if schema else []
            if not issues:
                break
            if attempt == tries:
                raise OutputInvalid(attempt, issues, usage_of(metrics.records[first_record:]))
            options = options.model_copy(update={"feedback": build_feedback(issues)})
        run_info = EngineRunInfo(
            **{
                **(state.report.get("run_info") or {}),
                **state.run_info,
                "engine": self.folder.name,
            },
            usage=usage_of(metrics.records[first_record:]),
            validation={"attempts": attempt},
        )
        return EngineResult(output=state.report, artifacts=state.artifacts, run_info=run_info)

