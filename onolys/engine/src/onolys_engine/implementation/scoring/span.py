"""Whole-session default and caller-selected spans: validation and the span record."""

import math
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import ValidationError

from onolys_engine.implementation.core.transcript_v1 import Transcript, TranscriptTurn
from onolys_engine.implementation.scoring.provenance import SpanInfo
from onolys_engine.implementation.scoring.result import CodedSpan, ResultWarning
from onolys_engine.implementation.utils.errors import InvalidCodedSpan


@dataclass(frozen=True)
class SpanChoice:
    """The transcript range selected for coding with measured duration and input warnings."""
    coded_span: CodedSpan | None  # None = whole session
    mode: Literal["whole", "explicit"]
    duration_s: int | None  # None when the transcript has no timestamps
    warnings: list[ResultWarning] = field(default_factory=list)
    selected_duration_ms: int | None = None  # of the selected turns; set by `prepare.select_span`

    def info(self) -> SpanInfo:
        """Record the selected range and duration in the report's run provenance."""
        bounds = self.coded_span.model_dump(exclude_none=True) if self.coded_span else {}
        return SpanInfo(mode=self.mode, duration_s=self.duration_s, **bounds)


def duration_s(transcript: Transcript) -> int | None:
    """Max over turns of `end_ms` (fallback `start_ms`), whole seconds (ceil); None if no turn
    has a timestamp."""
    ends = [
        t.end_ms if t.end_ms is not None else t.start_ms
        for t in transcript.turns
        if t.end_ms is not None or t.start_ms is not None
    ]
    return math.ceil(max(ends) / 1000) if ends else None


def select_coded_span(
    transcript: Transcript, coded_span: CodedSpan | dict[str, Any] | None = None
) -> SpanChoice:
    """Choose the whole transcript unless the caller supplies an explicit valid range."""
    dur = duration_s(transcript)
    if coded_span is None:
        return SpanChoice(None, "whole", dur)
    try:
        span = CodedSpan.model_validate(coded_span)
    except ValidationError as exc:
        raise InvalidCodedSpan(f"invalid_coded_span: {exc}") from exc
    if span.start_turn is not None:
        if span.end_turn > len(transcript.turns):
            raise InvalidCodedSpan("invalid_coded_span: turn range exceeds transcript length")
    elif not any(t.start_ms is not None for t in transcript.turns):
        raise InvalidCodedSpan("invalid_coded_span: time spans require turn timestamps")
    return SpanChoice(span, "explicit", dur)


def select_turns(
    transcript: Transcript, coded_span: CodedSpan | dict[str, Any] | None = None
) -> list[TranscriptTurn]:
    """Keep whole turns in a turn slice or overlapping a half-open time range.

    Untimed turns stay alongside timed ones. Time ranges require at least one timed turn
    and must select something. Selection does not change the transcript or enforce run limits.
    """
    span = select_coded_span(transcript, coded_span).coded_span
    if span is None:
        return list(transcript.turns)
    if span.start_turn is not None:
        return transcript.turns[span.start_turn:span.end_turn]
    selected = []
    for turn in transcript.turns:
        start = turn.start_ms
        end = turn.end_ms if turn.end_ms is not None else start
        if start is None or (start < span.end_ms and end > span.start_ms):
            selected.append(turn)
    if not selected:
        raise InvalidCodedSpan("invalid_coded_span: time range selects no turns")
    return selected
