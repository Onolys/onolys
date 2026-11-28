"""`Engine`: one loaded evaluation (a folder with `pipeline.yaml`) that can run a request."""

import asyncio
import json
from pathlib import Path

import yaml

from .constants import (
    CHECK_STEP_PREFIX,
    EVALUATIONS_DIR,
    PIPELINE_FILE,
    PROTOCOL_FILE,
    PROTOCOLS_DIR,
)
from .engine import EngineResult, RunInfo, RunUsage
from .errors import ConfigError, InputError
from .llm.types import MetricsCollector
from .loader import Pipeline, load_pipeline
from .request import CodedSpan, ProtocolInfo, RunOptions, RunRequest
from .runner import StepCall, run_entries
from .state import RunCtx, State
from .transcript_v1 import TranscriptV1
from .validate import build_feedback, validate_output
from .validated_run import OutputInvalid


class Engine:
    def __init__(self, folder: Path, pipeline: Pipeline, protocol: ProtocolInfo | None):
        self.folder, self.pipeline, self._protocol = folder, pipeline, protocol

    @classmethod
    def load(cls, evaluation: str | Path) -> "Engine":
        """`evaluation` is a name under `evaluations/` or any folder holding `pipeline.yaml`."""
        folder = EVALUATIONS_DIR / str(evaluation)
        if not folder.is_dir():
            folder = Path(evaluation)
        if not folder.is_dir():
            raise InputError(f"unknown evaluation {str(evaluation)!r}")
        pipeline = load_pipeline(folder)
        protocol = None
        if pipeline.protocol:
            data = yaml.safe_load(
                (PROTOCOLS_DIR / pipeline.protocol / PROTOCOL_FILE).read_text(encoding="utf-8")
            )
            protocol = ProtocolInfo(id=pipeline.protocol, version=data.get("version"), data=data)
        return cls(folder, pipeline, protocol)

    @staticmethod
    def evaluations() -> list[str]:
        if not EVALUATIONS_DIR.is_dir():
            return []
        return sorted(p.name for p in EVALUATIONS_DIR.iterdir() if (p / PIPELINE_FILE).is_file())

    def output_schema(self) -> dict | None:
        if self.pipeline.output_schema is None:
            return None
        return json.loads((self.folder / self.pipeline.output_schema).read_text(encoding="utf-8"))

    def protocol(self) -> ProtocolInfo:
        if self._protocol is None:
            raise ConfigError("this evaluation has no protocol")
        return self._protocol

    def _state(self, request: RunRequest, options: RunOptions, metrics) -> State:
        ctx = RunCtx(
            llm=options.llm, metrics=metrics, request_id=options.request_id,
            deadline=options.deadline, feedback=options.feedback,
            protocol=self._protocol, folder=self.folder,
        )
        return State(request=request, transcript=request.transcript, ctx=ctx)

    def check_input(self, transcript: TranscriptV1, coded_span: CodedSpan | None) -> None:
        """Run the pipeline's `checks.*` steps early, so bad input fails before a run."""
        state = self._state(
            RunRequest(transcript=transcript, coded_span=coded_span), RunOptions(), None
        )
        for entry in self.pipeline.entries:
            if isinstance(entry, StepCall) and entry.step.name.startswith(CHECK_STEP_PREFIX):
                state = entry.step.fn(state, **entry.with_)

    async def run(self, request: RunRequest, options: RunOptions | None = None) -> EngineResult:
        options = options or RunOptions()
        if options.deadline is None:
            return await self._run(request, options)
        remaining = options.deadline - asyncio.get_running_loop().time()
        async with asyncio.timeout(max(remaining, 0)):
            return await self._run(request, options)

    async def _run(self, request: RunRequest, options: RunOptions) -> EngineResult:
        metrics = MetricsCollector()
        schema = self.output_schema()
        tries = 1 + self.pipeline.output_retry
        for attempt in range(1, tries + 1):
            state = self._state(request, options, metrics)
            state = await run_entries(self.pipeline.entries, state, options.progress)
            issues = validate_output(state.report, schema) if schema else []
            if not issues:
                break
            if attempt == tries:
                raise OutputInvalid(attempt, issues, _usage(metrics))
            options = options.model_copy(update={"feedback": build_feedback(issues)})
        return EngineResult(
            output=state.report, artifacts=state, run_info=RunInfo(usage=_usage(metrics))
        )


def _usage(metrics: MetricsCollector) -> RunUsage:
    snap = metrics.snapshot()
    tiers = snap["by_tier"].values()
    return RunUsage(
        input_tokens=sum(t["input_tokens"] for t in tiers),
        output_tokens=sum(t["output_tokens"] for t in tiers),
        calls=snap["calls"],
    )
