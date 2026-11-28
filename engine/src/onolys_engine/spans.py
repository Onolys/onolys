"""Measuring a selected transcript portion and checking it against the portion limits."""

from collections.abc import Sequence

from .errors import SessionTooLong
from .transcript_v1 import TranscriptTurnV1, TranscriptV1


def selected_duration_ms(
    source: TranscriptV1, turns: Sequence[TranscriptTurnV1], span: dict | None,
) -> int | None:
    """Measure a validated selection; the source header describes only a whole session."""
    if span and span.get("start_ms") is not None:
        return span["end_ms"] - span["start_ms"]
    ends = [
        turn.end_ms if turn.end_ms is not None else turn.start_ms
        for turn in turns
        if turn.end_ms is not None or turn.start_ms is not None
    ]
    if span:
        starts = [turn.start_ms for turn in turns if turn.start_ms is not None]
        return max(ends) - min(starts) if ends and starts else None
    return max(ends) if ends else source.duration_ms


def validate_portion_limits(
    turns: Sequence[TranscriptTurnV1],
    duration_ms: int | None,
    *,
    max_duration_ms: int | None,
    max_words: int,
) -> None:
    """Reject an oversized coded portion without inspecting or changing source metadata.

    Callers with configurable duration checks may disable this duration cap and retain
    their existing warning/error policy. Word counts always use selected turns only.
    """
    if sum(len(turn.text.split()) for turn in turns) > max_words:
        raise SessionTooLong(
            f"session_too_long: coded portion exceeds {max_words} words; "
            "supply a narrower coded_span"
        )
    if max_duration_ms is not None and duration_ms is not None and duration_ms > max_duration_ms:
        raise SessionTooLong(
            "session_too_long: coded portion exceeds the duration limit; "
            "supply a narrower coded_span"
        )
