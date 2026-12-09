"""Measuring the duration of a selected transcript portion and checking it against the limit."""

from collections.abc import Sequence

from ..scoring.result import CodedSpan
from ..utils.constants import MITI_MAX_CODED_MINUTES, MS_PER_MINUTE
from ..utils.errors import InvalidCodedSpan, SessionTooLong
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


def require_duration_limit(duration_ms: int | None) -> None:
    """Reject a portion longer than the coding limit and ask for a narrower span."""
    if duration_ms is not None and duration_ms > MITI_MAX_CODED_MINUTES * MS_PER_MINUTE:
        raise SessionTooLong(
            f"duration_max: session longer than {MITI_MAX_CODED_MINUTES:g} min; "
            "supply a narrower coded_span"
        )


def check_coded_span(span: CodedSpan | None, audio_ms: int | None = None) -> None:
    """Check a coded span, and the length of the recording it selects from, with no transcript.

    A time span longer than the limit, or no span over a recording longer than it, raises
    `SessionTooLong`. A time span that starts at or after the end of the recording (when its
    length is known) selects nothing and raises `InvalidCodedSpan`; one that merely overhangs the
    end passes, as in `Engine.check_input`. A turn span needs the transcript, so it always passes.
    """
    if span is None:
        require_duration_limit(audio_ms)
    elif span.start_ms is not None:
        if audio_ms is not None and span.start_ms >= audio_ms:
            raise InvalidCodedSpan("invalid_coded_span: time range starts after the recording ends")
        require_duration_limit(span.end_ms - span.start_ms)
