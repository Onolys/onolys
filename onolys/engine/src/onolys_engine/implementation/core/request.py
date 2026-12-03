"""Caller-facing request, options and protocol types."""

from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, Field

from onolys_engine.implementation.utils.constants import (
    MAX_CHANGE_GOAL_CHARS,
    STAGE_ASSEMBLE,
    STAGE_CODE,
    STAGE_TIPS,
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_STARTED,
)

from ..scoring.provenance import SttRun
from ..scoring.result import CodedSpan
from .transcript_v1 import Transcript

Stage = Literal[STAGE_CODE, STAGE_TIPS, STAGE_ASSEMBLE]
StageStatus = Literal[STATUS_STARTED, STATUS_DONE, STATUS_FAILED]
ProgressCb = Callable[[Stage, StageStatus], None]


class RunRequest(BaseModel):
    """Session input and coding choices supplied by the caller for one evaluation."""
    transcript: Transcript
    speaker_map: dict[str, str] = Field(default_factory=dict)
    change_goal: str | None = Field(default=None, max_length=MAX_CHANGE_GOAL_CHARS)
    language: str | None = None
    coded_span: CodedSpan | None = None
    n_runs: int = 1
    preset: str | None = None
    model: str | None = None  # route name overriding the default model spec
    code_version: str | None = None
    stt_run: SttRun | None = None  # provenance of the transcription, carried into the report

    def params_view(self) -> dict[str, Any]:
        """The request as the report's `header.params` shows it: no transcript, map or STT."""
        view = self.model_dump(
            mode="json", exclude={"transcript", "speaker_map", "stt_run", "model"}
        )
        view["coded_span"] = self.coded_span.model_dump() if self.coded_span else None
        return view


class RunOptions(BaseModel):
    """Runtime controls and services supplied separately from the session input."""
    model_config = {"arbitrary_types_allowed": True}

    llm: Any = None  # LLMClient
    metrics: Any = None  # MetricsCollector the caller keeps, so usage survives a failed run
    progress: ProgressCb | None = None
    deadline: float | None = None  # absolute event-loop time
    request_id: str = ""
    feedback: str | None = None


class ProtocolInfo(BaseModel):
    """What the evaluation's protocol says: id, version, content hash and the rest as data."""

    id: str
    version: str | None = None
    hash: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
