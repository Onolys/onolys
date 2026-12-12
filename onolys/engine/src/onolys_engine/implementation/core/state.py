"""The one typed state every step reads and writes.

Slots marked [run] are reset for each repeated run and collected into `RunResult`.
"""

import asyncio
from dataclasses import dataclass, field
from typing import Any, Literal

from ..scoring.result import Classifier, GlobalScore, Instance, ResultWarning, Summary
from ..scoring.span import SpanChoice
from ..utils.constants import DEFAULT_TIER, MODEL_KINDS
from .allowed_pipelines import AllowedPipeline
from .clinician_detection import ClinicianDetection
from .request import RunRequest
from .transcript_v1 import Transcript, TranscriptTurn


@dataclass(frozen=True)
class RoleTurn:
    """A transcript turn tagged for coding as belonging to the subject or another speaker."""
    turn: TranscriptTurn
    role: str  # "subject" | "other"


@dataclass(frozen=True)
class Volley:
    """Subject speech grouped across gaps that contain only facilitative input."""
    id: str  # v1..vN
    # subject turns, possibly separated by facilitative input from others
    turns: list[TranscriptTurn]


@dataclass(frozen=True)
class Part:
    """A slice of a turn tracked by character offsets for independent coding."""
    id: str  # "p{turn_no}.{part_no}", turn_no = 1-based transcript position
    turn_id: str  # the transcript turn it lies in
    volley_id: str  # volley at segment time
    start: int  # code points into the turn's text
    end: int
    text: str  # turn.text[start:end]


@dataclass
class RunCtx:
    """Shared services, evaluation settings and progress data used by pipeline steps."""
    llm: Any = None
    metrics: Any = None
    request_id: str = ""
    deadline: float | None = None
    feedback: str | None = None
    protocol: Any = None  # ProtocolInfo
    folder: Any = None  # the evaluation folder
    model: str = DEFAULT_TIER  # the one model spec of this run
    clinician_detection_model_kind: Literal[*MODEL_KINDS] | None = None  # pinned Eval selection
    # Set by the runner for each repeated run; a step calls `mark_warm` after its warm-up call.
    warmed: asyncio.Event | None = None
    # Stages a step marks failed without raising (degraded output).
    failed_stages: set[str] = field(default_factory=set)
    # Shared with shallow parallel/repeat contexts, isolated between Engine.run calls.
    prompt_hashes: dict[str, str] = field(default_factory=dict)
    tip_prompt_hashes: dict[str, str] = field(default_factory=dict)
    allowed_pipeline: AllowedPipeline | None = None  # the validated segmentation and coder
    part_fewshot: str | None = None  # rendered examples for the part coder
    # Metrics records before the first call of the tips stage (code calls come first).
    records_before_tips: int | None = None

    def mark_warm(self) -> None:
        """Let later coding passes start when the first signals readiness."""
        if self.warmed is not None:
            self.warmed.set()


@dataclass
class State:
    """The transcript and intermediate results carried from step to step."""
    request: RunRequest
    transcript: Transcript
    ctx: RunCtx
    turns: list[RoleTurn] = field(default_factory=list)
    clinician_detection: ClinicianDetection | None = None
    span: SpanChoice | None = None
    volleys: list[Volley] = field(default_factory=list)
    parts: list[Part] = field(default_factory=list)  # run-invariant, set once like volleys
    run_index: int = 0
    instances: list[Instance] = field(default_factory=list)  # [run]
    classifier: Classifier | None = None  # [run]
    scores: dict[str, GlobalScore] = field(default_factory=dict)  # [run]
    poor_practice: dict[str, bool] = field(default_factory=dict)  # [run] poor practice cited
    counts: dict[str, int] = field(default_factory=dict)  # [run]
    summaries: dict[str, Summary] = field(default_factory=dict)  # [run]
    runs: list = field(default_factory=list)  # RunResult per surviving run
    aggregate: Any = None
    tip_proposals: list[dict[str, Any]] = field(default_factory=list)
    tips: Any = None
    tip_warnings: list = field(default_factory=list)  # report-level warnings from the tips
    report: dict = field(default_factory=dict)
    run_info: dict = field(default_factory=dict)
    artifacts: dict = field(default_factory=dict)
    warnings: list[ResultWarning] = field(default_factory=list)  # append-only


def fresh_run_slots() -> dict[str, Any]:
    """Empty values for the [run] slots, to start each repeated run clean."""
    return {
        "instances": [], "classifier": None, "scores": {}, "poor_practice": {},
        "counts": {}, "summaries": {}, "tip_proposals": [],
    }
