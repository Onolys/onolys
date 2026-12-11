"""`Engine`: one loaded evaluation (a folder with `pipeline.yaml`) that can run a request."""

import asyncio
import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from ..llm import DecisionQuestion, DecisionRequest, LLMClient, Message, MetricsCollector, send_json
from ..scoring.provenance import RunUsage, usage_of
from ..scoring.result import CodedSpan
from ..steps.code.part_prompt import load_part_fewshot
from ..steps.common.prompt import output_format, render
from ..utils.constants import (
    DEFAULT_TIER,
    DETECT_CLINICIAN_PROMPT,
    DETECT_CLINICIAN_QUESTION,
    DETECT_CLINICIAN_TIER,
    DETECT_CLINICIAN_TURN_CHARS,
    DETECT_CLINICIAN_TURNS,
    DETECT_CLINICIAN_UNIT,
    EVALUATIONS_DIR,
    MODEL_KINDS,
    PIPELINE_FILE,
    ROLE_OTHER,
    UNKNOWN_SPEAKER,
)
from ..utils.errors import ConfigError, InputError, OutputInvalid
from ..utils.validate import build_feedback, validate_output
from .allowed_pipelines import AllowedPipeline
from .loader import LineComparison, Pipeline, calls_of, coder_call, load_pipeline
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


class ClinicianDetectionResponse(BaseModel):
    """The model's structured answer about speaker A."""

    model_config = ConfigDict(extra="forbid")

    first_speaker_is: Literal["clinician", "client"]


class ClinicianDetection(ClinicianDetectionResponse):
    """The original speaker label, speaker A's role, the model and any classifier probabilities."""

    speaker: str
    model: str
    probabilities: dict[str, float] | None = None


class EngineResult(BaseModel):
    """The validated output and artifacts, with usage including any retried attempts."""
    output: dict
    artifacts: Any = None
    run_info: EngineRunInfo


class Engine:
    """A loaded evaluation that applies a configured sequence of steps to a transcript."""
    def __init__(
        self, folder: Path, pipeline: Pipeline, protocol: ProtocolInfo | None, *,
        part_fewshot: str | None = None,
    ):
        self.folder, self.pipeline, self._protocol = folder, pipeline, protocol
        self._part_fewshot = part_fewshot

    @classmethod
    def load(cls, evaluation: str | Path) -> "Engine":
        """Load a name from `config/evaluations/` or a folder holding `pipeline.yaml`."""
        folder = EVALUATIONS_DIR / str(evaluation)
        if not folder.is_dir():
            folder = Path(evaluation)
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
                and (speaker_map or not entry.step.known_roles)
            ):
                state = entry.step.fn(state, **entry.with_)
        return [rt.turn for rt in state.turns]

    @staticmethod
    def detection_speakers(turns: list[TranscriptTurn]) -> list[str]:
        """Find the two main known speakers or reject a transcript with too few candidates."""
        words: dict[str, int] = {}
        for t in turns:
            if t.speaker != UNKNOWN_SPEAKER:
                words[t.speaker] = words.get(t.speaker, 0) + len(t.text.split())
        if len(words) < 2:
            raise InputError("clinician detection needs two distinct speakers")
        return sorted(words, key=lambda s: -words[s])[:2]  # stable: ties by first seen

    async def detect_clinician(
        self, turns: list[TranscriptTurn], *, llm: LLMClient, model: str = DETECT_CLINICIAN_TIER,
        model_kind: Literal[*MODEL_KINDS] = "chat",
        metrics: MetricsCollector | None = None, deadline: float | None = None,
    ) -> ClinicianDetection:
        """Identify the clinician from anonymized opening turns of the two main speakers."""
        pair = set(self.detection_speakers(turns))
        window = [t for t in turns if t.speaker in pair][:DETECT_CLINICIAN_TURNS]
        names = list(dict.fromkeys(t.speaker for t in window))
        if len(names) < 2:  # the other speaker first appears after the window: still B
            names = [*names, *(s for s in pair if s not in names)]
        letters = dict(zip(names, "AB", strict=False))
        text = "\n".join(
            f"{letters[t.speaker]}: " + " ".join(t.text.split())[:DETECT_CLINICIAN_TURN_CHARS]
            for t in window
        )
        instructions = self.protocol().data["instructions"][DETECT_CLINICIAN_PROMPT]
        probabilities = None
        if model_kind == "classifier":
            question = DecisionQuestion(
                name=DETECT_CLINICIAN_QUESTION,
                instructions=render(instructions, output_format=None).strip(),
                choices=[
                    ("clinician", "Speaker A is the clinician and speaker B is the client."),
                    ("client", "Speaker A is the client and speaker B is the clinician."),
                ],
            )
            decision = await llm.decide(DecisionRequest(
                model=model, input=text, questions=[question],
                unit=DETECT_CLINICIAN_UNIT, deadline=deadline,
            ), metrics)
            answer = decision.answers[question.name]
            first_speaker_is, probabilities, used_model = (
                answer.choice, answer.probabilities, decision.model,
            )
        else:
            system = render(instructions, output_format=output_format(ClinicianDetectionResponse))
            result = await send_json(
                llm, [Message("system", system), Message("user", text)], ClinicianDetectionResponse,
                model=model, metrics=metrics, deadline=deadline, unit=DETECT_CLINICIAN_UNIT,
            )
            first_speaker_is, used_model = result.parsed.first_speaker_is, result.model
        return ClinicianDetection(
            speaker=names[0] if first_speaker_is == "clinician" else names[1],
            first_speaker_is=first_speaker_is,
            model=used_model,
            probabilities=probabilities,
        )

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

