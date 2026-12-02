"""Measuring a selected transcript portion and checking it against the portion limits."""

from collections.abc import Sequence

from ..utils.errors import SessionTooLong
from .transcript_v1 import Transcript, TranscriptTurn


def selected_duration_ms(
    source: Transcript, turns: Sequence[TranscriptTurn], span: dict | None,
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


def validate_portion_limits(turns: Sequence[TranscriptTurn], *, max_words: int) -> None:
    """Reject an oversized coded portion without inspecting or changing source metadata.

    Word counts use the selected turns only.
    """
    if sum(len(turn.text.split()) for turn in turns) > max_words:
        raise SessionTooLong(
            f"session_too_long: coded portion exceeds {max_words} words; "
            "supply a narrower coded_span"
        )
