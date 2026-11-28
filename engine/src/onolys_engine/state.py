"""The one typed state every step reads and writes.

Slots marked [run] are reset for each repeated run and collected into `RunResult`.
"""

import asyncio
from dataclasses import dataclass, field
from typing import Any

from .request import RunRequest
from .transcript_v1 import TranscriptV1


@dataclass
class ResultWarning:
    code: str
    detail: str = ""
    severity: str = "warning"


@dataclass
class RunResult:
    run_index: int
    instances: list = field(default_factory=list)
    scores: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)
    summaries: dict = field(default_factory=dict)
    warnings: list[ResultWarning] = field(default_factory=list)


@dataclass
class RunCtx:
    llm: Any = None
    metrics: Any = None
    request_id: str = ""
    deadline: float | None = None
    feedback: str | None = None
    protocol: Any = None
    folder: Any = None
    # Set by the runner for each repeated run; a step calls `mark_warm` after its warm-up call.
    warmed: asyncio.Event | None = None
    # Stages a step marks failed without raising (degraded output).
    failed_stages: set[str] = field(default_factory=set)

    def mark_warm(self) -> None:
        if self.warmed is not None:
            self.warmed.set()


@dataclass
class State:
    request: RunRequest
    transcript: TranscriptV1
    ctx: RunCtx
    turns: list = field(default_factory=list)
    span: Any = None
    volleys: list = field(default_factory=list)
    run_index: int = 0
    instances: list = field(default_factory=list)  # [run]
    scores: dict = field(default_factory=dict)  # [run]
    counts: dict = field(default_factory=dict)  # [run]
    summaries: dict = field(default_factory=dict)  # [run]
    runs: list[RunResult] = field(default_factory=list)
    aggregate: Any = None
    tips: Any = None
    report: dict = field(default_factory=dict)
    warnings: list[ResultWarning] = field(default_factory=list)  # append-only


def fresh_run_slots() -> dict[str, Any]:
    """Empty values for the [run] slots, to start each repeated run clean."""
    return {"instances": [], "scores": {}, "counts": {}, "summaries": {}}
