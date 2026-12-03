"""Compare authorable counts and globals, computing summary differences from them."""
from collections.abc import Mapping
from typing import Annotated, Literal, TypedDict

from pydantic import Field

from ..contracts import Contract
from ..gold import (
    COUNT_IDS,
    GLOBAL_IDS,
    CountId,
    GlobalId,
    Globals,
    QualityLabel,
)
from .formulas import compute_summaries

# Gold counts remain strict integers; lean multi-run reports expose count means.
ScoreCount = Annotated[int | float, Field(ge=0, allow_inf_nan=False)]
ScoreCounts = Annotated[dict[CountId, ScoreCount], Field(min_length=10, max_length=10)]


class Scores(Contract):
    """Adapter boundary for complete counts and globals."""

    counts: ScoreCounts
    globals: Globals


class PartialScores(Contract):
    """Possibly partial human labels; missing or null entries are "not labeled".

    Gold counts/globals may omit keys or hold nulls; those fields are skipped in
    comparisons.
    """

    counts: dict[CountId, ScoreCount | None] = Field(default_factory=dict)
    globals: dict[GlobalId, Annotated[int, Field(ge=1, le=5)] | None] | None = None
    quality_label: QualityLabel | None = None


class Difference(TypedDict):
    """Paired values and their signed and absolute gaps, which require both sides to be defined."""
    gold: float | int | None
    ours: float | int | None
    diff: float | int | None
    abs_diff: float | int | None


class SessionComparison(TypedDict):
    """Per-measure gaps between the human reference and the model output for one interview."""
    schema: Literal["compare.v1"]
    quality_label: QualityLabel | None
    counts: dict[str, Difference]
    globals: dict[str, Difference]
    summaries: dict[str, Difference]
    notes: list[str]


def _differences(gold: Mapping[str, float | int | None],
                 ours: Mapping[str, float | int | None]) -> dict[str, Difference]:
    """Subtract the human reference from the model value wherever both are defined."""
    rows = {}
    for key, reference in gold.items():
        value = ours.get(key)
        diff = None if reference is None or value is None else value - reference
        rows[key] = Difference(gold=reference, ours=value, diff=diff,
                               abs_diff=None if diff is None else abs(diff))
    return rows


def _complete(values: Mapping[str, float | int | None] | None,
              ids: tuple[str, ...]) -> dict[str, float | int | None]:
    """Expand a sparse label map to all expected IDs, filling absent values with None."""
    return {key: (values or {}).get(key) for key in ids}


def compare(gold: Scores | PartialScores, ours: Scores | PartialScores) -> SessionComparison:
    """Compare two adapters' values, recomputing all summaries with the same pack.

    Only fields present (non-null) on both sides yield a difference; others keep
    their value(s) with a null diff.
    """
    gold_counts, gold_globals = _complete(gold.counts, COUNT_IDS), _complete(gold.globals, GLOBAL_IDS)
    our_counts, our_globals = _complete(ours.counts, COUNT_IDS), _complete(ours.globals, GLOBAL_IDS)
    return SessionComparison(
        schema="compare.v1",
        quality_label=getattr(gold, "quality_label", None),
        counts=_differences(gold_counts, our_counts),
        globals=_differences(gold_globals, our_globals),
        summaries=_differences(compute_summaries(gold_counts, gold_globals),
                               compute_summaries(our_counts, our_globals)),
        notes=[
            ("Gold uses one consensus coder; measured agreement is limited by this reference "
             "and does not establish inter-rater reliability or official MITI validation."),
            ("Rule mismatch: engine volley rules and CASAA row coding can produce different "
             "counts even when the same words are identified."),
        ],
    )
