"""Caller-facing request, options and protocol types."""

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field

from .transcript_v1 import TranscriptV1

ProgressCallback = Callable[[str, str], None]


class CodedSpan(BaseModel):
    """Half-open range of milliseconds or of zero-based turns; give exactly one pair."""

    start_ms: int | None = None
    end_ms: int | None = None
    start_turn: int | None = None
    end_turn: int | None = None


class RunRequest(BaseModel):
    transcript: TranscriptV1
    speaker_map: dict[str, str] = Field(default_factory=dict)
    change_goal: str | None = None
    language: str | None = None
    coded_span: CodedSpan | None = None
    n_runs: int = 1
    seed: str | None = None
    preset: str | None = None
    model: str | None = None


class RunOptions(BaseModel):
    model_config = {"arbitrary_types_allowed": True}

    llm: Any = None  # LLMClient
    progress: ProgressCallback | None = None
    deadline: float | None = None  # absolute event-loop time
    request_id: str = ""
    feedback: str | None = None


class ProtocolInfo(BaseModel):
    """What the evaluation's protocol file says: id, version and the rest as data."""

    id: str
    version: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
