"""Measuring the duration of a selected transcript portion."""

from collections.abc import Sequence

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

