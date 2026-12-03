"""Build summary rows, explanation text and representative evidence for a report."""

from collections.abc import Sequence

from onolys_engine.implementation.report.base import Instance, Line, Warning
from onolys_engine.implementation.report.model import (
    Explanation,
    SummaryEntry,
    SummaryReference,
    SummaryValue,
)
from onolys_engine.implementation.scoring.result import MitiResult, SummaryStat
from onolys_engine.implementation.scoring.tone import ToneRules
from onolys_engine.implementation.utils.constants import REASON_WITHHELD_TONE_CODE

# Engine templates (neutral wording; linted against the banned list by a unit test).
HEADLINE_NEUTRAL = "Onolys's reading"
SCORED_ONLY = "Onolys scored {o}."
COUNTED_ONLY = "Onolys counted {o}."
NOTE_ONOLYS = "Onolys values only. Reference levels, not pass marks."


def template_strings() -> list[str]:
    """Collect the fixed wording so the tone check can inspect it."""
    return [HEADLINE_NEUTRAL, SCORED_ONLY, COUNTED_ONLY, NOTE_ONOLYS]


def onolys_summaries(summaries: Sequence[dict], onolys: dict[str, SummaryStat]
                     ) -> list[SummaryEntry]:
    """Combine summary statistics with the protocol's reference values."""
    out = []
    for s in summaries:
        ref = s.get("reference")
        o = onolys[s["id"]]
        out.append(SummaryEntry(
            id=s["id"], label=s["label"],
            onolys=SummaryValue(value=o.mean, label=o.label),
            reference=SummaryReference(fair=ref["fair"], good=ref["good"]) if ref else None,
            note=NOTE_ONOLYS))
    return out


def representative_instances(result: MitiResult, code: str) -> list[Instance]:
    """Counted instances of `code` from the representative run."""
    idx = result.aggregate.representative_run
    run = next(r for r in result.results if r.run_index == idx)
    return [Instance(id=i.id, turn_id=i.turn_id, start=i.start, end=i.end, quote=i.quote,
                     rationale=i.rationale)
            for i in run.instances if i.counted and i.code == code]


def _num(v: float) -> str:
    """Format a value with up to two decimal places and no trailing zeros."""
    return str(int(v)) if float(v).is_integer() else f"{v:.2f}".rstrip("0").rstrip(".")


def _line(x: Line) -> Line:
    """Copy the excerpt and offsets into a quote without coding details."""
    return Line(turn_id=x.turn_id, start=x.start, end=x.end, quote=x.quote)


def explain(*, item_id: str, kind: str, onolys_value: float | None,
            reason: str | None, onolys_lines: Sequence[Line], rules: ToneRules,
            ) -> tuple[Explanation, list[Warning]]:
    """Explain the score or count and keep the evidence. Withhold any model reason
    that fails the tone lint and return a warning."""
    warnings: list[Warning] = []
    body: list[str] = []
    if onolys_value is not None:
        body.append((COUNTED_ONLY if kind == "count" else SCORED_ONLY).format(
            o=_num(onolys_value)))
    if reason:
        if rules.lint(reason):
            warnings.append(Warning(code=REASON_WITHHELD_TONE_CODE, item_id=item_id))
        else:
            body.append(reason)
    return Explanation(headline=HEADLINE_NEUTRAL, body=body,
                       onolys_lines=[_line(x) for x in onolys_lines]), warnings


__all__ = ["explain", "onolys_summaries",
           "representative_instances", "template_strings"]
