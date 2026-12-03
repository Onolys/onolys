"""Aggregate the runs of one evaluation: mean/min/max/values and the representative run."""

import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from onolys_engine.implementation.scoring.formulas import display_digits, label_for
from onolys_engine.implementation.scoring.result import (
    Aggregate,
    Reference,
    RunResult,
    Stat,
    SummaryStat,
)


def _stat(values: list[float]) -> Stat:
    """Summarize the spread across runs and keep the underlying values for inspection."""
    return Stat(mean=statistics.fmean(values), min=min(values), max=max(values), values=values)


def _summary_stat(
    values: list[float | None], ref: Reference | None, fmt: object = None
) -> SummaryStat:
    """Skip undefined ratios when averaging and label the mean against reference thresholds."""
    known = [v for v in values if v is not None]
    mean = statistics.fmean(known) if known else None
    return SummaryStat(
        mean=mean,
        min=min(known) if known else None,
        max=max(known) if known else None,
        values=values,
        label=label_for(mean, ref.model_dump() if ref else None, display_digits(fmt)),
        reference=ref,
    )


def _vectors(runs: list[RunResult]) -> list[list[float]]:
    """One vector per run: counts, global scores, then summary values. A summary that is None in
    any run is left out for all runs (nothing to compare)."""
    first = runs[0]
    keys: list[tuple[str, str]] = [("c", k) for k in first.counts]
    keys += [("g", k) for k in first.globals]
    keys += [
        ("s", k) for k in first.summaries if all(r.summaries[k].value is not None for r in runs)
    ]

    def val(r: RunResult, kind: str, k: str) -> float:
        if kind == "c":
            return float(r.counts[k])
        if kind == "g":
            return float(r.globals[k].score)
        return float(r.summaries[k].value)  # type: ignore[arg-type]

    return [[val(r, kind, k) for kind, k in keys] for r in runs]


def representative_run(runs: list[RunResult]) -> int:
    """`run_index` of the run closest to the mean vector.

    Each dimension is divided by its range across runs (dimensions where all runs agree are
    dropped), so counts, 1-5 scores and ratios weigh alike. Smallest Euclidean distance to the
    per-dimension mean wins; ties go to the lowest `run_index`."""
    vecs = _vectors(runs)
    dims = list(zip(*vecs, strict=True))
    means = [statistics.fmean(d) for d in dims]
    ranges = [max(d) - min(d) for d in dims]

    def dist(v: list[float]) -> float:
        return sum(((x - m) / r) ** 2 for x, m, r in zip(v, means, ranges, strict=True) if r > 0)

    return min((dist(v), r.run_index) for v, r in zip(vecs, runs, strict=True))[1]


def aggregate(runs: list[RunResult], summaries: Sequence[Mapping[str, Any]]) -> Aggregate:
    """mean/min/max/values over the runs (in run order) for counts, globals and summaries, plus
    `representative_run`. With one run the aggregate equals it. `summaries` is the protocol's
    summary list (for each one's display format)."""
    if not runs:
        raise ValueError("aggregate needs at least one run")
    formats = {s["id"]: s.get("format") for s in summaries}
    out = {}
    for sid in runs[0].summaries:
        ref = runs[0].summaries[sid].reference
        out[sid] = _summary_stat([r.summaries[sid].value for r in runs], ref, formats.get(sid))
    return Aggregate(
        counts={k: _stat([float(r.counts[k]) for r in runs]) for k in runs[0].counts},
        globals={k: _stat([float(r.globals[k].score) for r in runs]) for k in runs[0].globals},
        summaries=out,
        representative_run=representative_run(runs),
    )
