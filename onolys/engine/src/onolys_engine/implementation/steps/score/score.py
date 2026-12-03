"""Scoring steps: caps, rules, counts and summaries. "Code decides" after the model proposes;
everything comes from the protocol's `items[]`, `rules[]` and `summaries[]`."""

from typing import Any

from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.state import State
from onolys_engine.implementation.scoring.counts import apply_protocol_rules, count_instances
from onolys_engine.implementation.scoring.formulas import compute_summaries
from onolys_engine.implementation.scoring.result import ResultWarning
from onolys_engine.implementation.steps.common.prompt import items_of
from onolys_engine.implementation.utils.constants import CAPPED_CODE

CAP_WHEN_POOR_PRACTICE = "poor_practice_cited"


def _cap_for(item: dict[str, Any], score: int, poor_cited: bool) -> int | None:
    """Lowest applicable cap below `score`, or None. Only the item's own `caps[]` count."""
    maxes = [
        c["max"]
        for c in item.get("caps", [])
        if c["when"] == CAP_WHEN_POOR_PRACTICE and poor_cited and score > c["max"]
    ]
    return min(maxes) if maxes else None


@step("globals.cap", reads={"scores", "poor_practice"}, writes={"scores", "warnings"})
def cap(state: State) -> State:
    """Lower a global's score to its item's cap when poor practice was cited (`source:
    "capped"`; `raw_score` keeps the model's score). Caps are manual content: the protocol's
    items declare them."""
    for item in items_of(state.ctx.protocol.data, "global"):
        score = state.scores.get(item["id"])
        if score is None:
            continue
        limit = _cap_for(item, score.raw_score, state.poor_practice.get(item["id"], False))
        if limit is None:
            continue
        state.scores[item["id"]] = score.model_copy(update={"score": limit, "source": "capped"})
        state.warnings.append(
            ResultWarning(
                code=CAPPED_CODE,
                severity="info",
                item_id=item["id"],
                detail=f"score {score.raw_score} capped to {limit}: poor practice cited",
            )
        )
    return state


@step("rules.apply", reads={"instances"}, writes={"instances"})
def rules(state: State) -> State:
    """Apply utterance rules before volley rules, keeping excluded codes as evidence."""
    state.instances = apply_protocol_rules(
        state.instances, state.ctx.protocol.data.get("rules", [])
    )
    return state


@step("score.count", reads={"instances"}, writes={"counts"})
def count(state: State) -> State:
    """Tally eligible instances by protocol code and include zeros for absent codes."""
    count_ids = [i["id"] for i in items_of(state.ctx.protocol.data, "count")]
    state.counts = count_instances(state.instances, count_ids)
    return state


@step("score.formulas", reads={"counts", "scores"}, writes={"summaries"})
def formulas(state: State) -> State:
    """Compute summary values using the code totals and final global ratings."""
    final = {k: g.score for k, g in state.scores.items()}
    state.summaries = compute_summaries(
        state.ctx.protocol.data.get("summaries", []), state.counts, final
    )
    return state
