"""`Engine`: one loaded evaluation (a folder with `pipeline.yaml`) that can run a request."""

import asyncio
import json
from pathlib import Path

from .constants import DEFAULT_TIER, EVALUATIONS_DIR, PIPELINE_FILE, ROLE_OTHER
from .errors import ConfigError, InputError, OutputInvalid
from .llm.types import MetricsCollector
from .loader import Pipeline, load_pipeline
from .models.engine import EngineResult, RunInfo, RunUsage
from .models.result import CodedSpan
from .models.volley import RoleTurn
from .protocol import load_protocol
from .request import ProtocolInfo, RunOptions, RunRequest
from .runner import StepCall, run_entries
from .state import RunCtx, State
from .transcript_v1 import TranscriptTurnV1, TranscriptV1
from .validate import build_feedback, validate_output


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
        protocol = load_protocol(pipeline.protocol) if pipeline.protocol else None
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

    def validate(self, output: dict) -> list:
        """Issues (`.path`, `.message`) of `output` against this evaluation's output schema; empty
        when it conforms or the evaluation has no schema."""
        schema = self.output_schema()
        return validate_output(output, schema) if schema else []

    def protocol(self) -> ProtocolInfo:
        if self._protocol is None:
            raise ConfigError("this evaluation has no protocol")
        return self._protocol

    def _state(self, request: RunRequest, options: RunOptions, metrics) -> State:
        ctx = RunCtx(
            llm=options.llm, metrics=metrics, request_id=options.request_id,
            deadline=options.deadline, feedback=options.feedback,
            protocol=self._protocol, folder=self.folder, model=request.model or DEFAULT_TIER,
        )
        return State(
            request=request, transcript=request.transcript, ctx=ctx,
            turns=[RoleTurn(t, ROLE_OTHER) for t in request.transcript.turns],
        )

    def check_input(
        self, transcript: TranscriptV1, coded_span: CodedSpan | None
    ) -> list[TranscriptTurnV1]:
        """Run the pipeline's `early` steps (span selection and the role-free checks), so bad
        input fails before a run is reserved. Return the selected transcript turns.
        Every turn counts as `other`: no roles are known."""
        request = RunRequest(transcript=transcript, coded_span=coded_span)
        state = self._state(request, RunOptions(), None)
        for entry in self.pipeline.entries:
            if isinstance(entry, StepCall) and entry.step.early:
                state = entry.step.fn(state, **entry.with_)
        return [rt.turn for rt in state.turns]

    async def run(self, request: RunRequest, options: RunOptions | None = None) -> EngineResult:
        options = options or RunOptions()
        if options.deadline is None:
            return await self._run(request, options)
        remaining = options.deadline - asyncio.get_running_loop().time()
        async with asyncio.timeout(max(remaining, 0)):
            return await self._run(request, options)

    async def _run(self, request: RunRequest, options: RunOptions) -> EngineResult:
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
                raise OutputInvalid(attempt, issues, _usage(metrics.records[first_record:]))
            options = options.model_copy(update={"feedback": build_feedback(issues)})
        run_info = RunInfo(
            **{
                **(state.report.get("run_info") or {}),
                **state.run_info,
                "engine": self.folder.name,
            },
            usage=_usage(metrics.records[first_record:]),
            validation={"attempts": attempt},
        )
        return EngineResult(output=state.report, artifacts=state.artifacts, run_info=run_info)


_COUNTERS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")


def _usage(records: list[dict]) -> RunUsage:
    """Calls, tokens and cost of the given metrics records (cost is None if any price is)."""
    prices = [r["cost_usd"] for r in records]
    return RunUsage(
        calls=len(records),
        cost_usd=None if any(p is None for p in prices) else sum(prices),
        **{k: sum(r[k] for r in records) for k in _COUNTERS},
    )
