"""Evaluation defaults, engine capabilities, and eval limits."""
from functools import cache
from typing import Literal

from onolys_engine import Engine

DEFAULT_EVALUATION = "miti"
LINE_TABLE_EVALUATION = DEFAULT_EVALUATION
IDENTIFIER_PATTERN = r"[a-z0-9]+(?:-[a-z0-9]+)*"  # dataset ids: lowercase words joined by hyphens
COUNT_TOLERANCE = 0.6  # lines, inclusive
GLOBAL_TOLERANCE = 0.4  # points, inclusive
LINE_CONTEXT_EXCHANGES = 2  # complete exchanges on either side
UPLOAD_WORKERS = 16
RunTask = Literal["coding", "clinician_detection"]
CODING_TASK: RunTask = "coding"
DETECTION_TASK: RunTask = "clinician_detection"
DATASET_TRANSCRIPT = "transcript.json"
DATASET_GOLD = "gold.json"
DATASET_AUDIO = "raw/audio.mp3"


@cache
def evaluation_names() -> tuple[str, ...]:
    """Cache the engine's list of supported evaluation IDs for the current process."""
    return tuple(Engine.evaluations())


@cache
def _line_comparisons() -> dict[str, str]:
    """Cache the engine's per-utterance output mode for each supported evaluation."""
    return {name: Engine.load(name).line_comparison for name in evaluation_names()}


def supports_lines(engine: str) -> bool:
    """Whether an evaluation yields per-line output that line metrics may score and drill-down may show."""
    return _line_comparisons().get(engine, "none") != "none"


def uses_quotes_only(engine: str) -> bool:
    """Whether this evaluation shows quotes without reasons in line comparisons."""
    return _line_comparisons().get(engine) == "quote_only"
