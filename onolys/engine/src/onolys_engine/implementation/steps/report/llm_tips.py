"""`llm.tips`: the model proposes tips, code validates them.

One call sees only Onolys's own representative run (counted instances, globals with reasons,
summaries against their reference) and the clinician's turns, each with the preceding client
turn. The clinician's rating and any comparison never reach the prompt, so tips derive from
Onolys's rating alone.

Code then checks every proposal: the item is in the protocol, the quote is found in the named
clinician turn (`locate`) and replaced by the real substring with offsets, the alternative is
non-empty, at most two sentences and not a copy of the quote, at most two tips per item and one
per (item, turn), and every text passes the tone lint. The first `keep` valid tips are kept (the
pool). `show` is how many the product displays; the step ignores it, `Engine.tips_show` reads it
and the loader checks it.
Fewer than three valid triggers one retry that lists the violations (codes, plus the length
limits for `field_too_long`; never the offending text); still fewer ships fewer with
`fewer_tips`; an exhausted bad-output retry or transient provider failure can ship no tips with
`tips_failed` and mark the tips stage failed while the report still publishes.
Model choice, limits and sampling belong to the route.
"""

import json
import re
from typing import Any

from pydantic import BaseModel

from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.state import RoleTurn, State
from onolys_engine.implementation.llm import LLMBadOutput, LLMError, Message, send_cached
from onolys_engine.implementation.llm.errors import is_transient
from onolys_engine.implementation.report.base import Tip, TipQuote, Warning
from onolys_engine.implementation.report.config import load_report_config
from onolys_engine.implementation.scoring.locate import locate
from onolys_engine.implementation.scoring.result import Aggregate, RunResult
from onolys_engine.implementation.scoring.tone import ToneRules
from onolys_engine.implementation.steps.common.prompt import (
    instruction_variables,
    items_block,
    output_format,
    read_prompt,
    render,
)
from onolys_engine.implementation.steps.common.replies import Proposal, TipsResponse
from onolys_engine.implementation.steps.prepare.prepare import language_of, mark_roles
from onolys_engine.implementation.utils.constants import (
    ALTERNATIVE_EMPTY_CODE,
    ALTERNATIVE_MAX,
    ALTERNATIVE_SAME_AS_QUOTE_CODE,
    ALTERNATIVE_TOO_LONG_CODE,
    BAD_OUTPUT_RETRIES,
    DUPLICATE_ITEM_TURN_CODE,
    EMPTY_TEXT_CODE,
    FEWER_TIPS_CODE,
    FIELD_TOO_LONG_CODE,
    ITEM_LIMIT_CODE,
    MAX_ALTERNATIVE_SENTENCES,
    MAX_TIPS_PER_ITEM,
    MAX_TIPS_PROPOSED,
    MIN_TIPS,
    NOT_CLINICIAN_TURN_CODE,
    OBSERVATION_MAX,
    QUOTE_MAX,
    QUOTE_NOT_FOUND_CODE,
    ROLE_OTHER,
    ROLE_SUBJECT,
    SENTENCE_MAX,
    STAGE_TIPS,
    TIPS_FAILED_CODE,
    TITLE_MAX,
    TONE_CODE,
    UNKNOWN_ITEM_CODE,
)

SYSTEM_MESSAGE = "Propose coaching tips from the rating in the user message."


class TipsArtifact(BaseModel):
    """Validated tips plus the raw model proposals (for audit; never shown to users)."""

    valid: list[Tip]
    proposals: list[dict[str, Any]]


LIMITS_MESSAGE = (
    f"Over a length limit (characters): title {TITLE_MAX}, observation {OBSERVATION_MAX}, "
    f"alternative {ALTERNATIVE_MAX}, why_it_matters {SENTENCE_MAX}, quote text {QUOTE_MAX}. "
    "Shorten the fields to fit."
)


def _too_long(p: Proposal) -> bool:
    """A field over its limit: the tip is dropped and re-proposed (like `alternative_too_long`)."""
    return (
        len(p.title or "") > TITLE_MAX
        or len(p.observation) > OBSERVATION_MAX
        or len(p.alternative) > ALTERNATIVE_MAX
        or len(p.why_it_matters) > SENTENCE_MAX
        or len(p.quote.text) > QUOTE_MAX
    )


def _sentences(text: str) -> int:
    """Count nonempty chunks split at sentence punctuation followed by whitespace."""
    return len([s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()])


def _squash(text: str) -> str:
    """Fold case and collapse separators when checking if a suggestion repeats the quote."""
    return re.sub(r"\W+", " ", text.casefold()).strip()


def _clinician_turns(state: State) -> list[dict[str, Any]]:
    """Clinician turns of the coded span, each with the preceding client turn (context only)."""
    marked, _ = mark_roles(state.transcript, state.request.speaker_map)
    keep = {rt.turn.id for rt in state.turns}
    out: list[dict[str, Any]] = []
    prev: RoleTurn | None = None
    for rt in marked:
        if rt.role == ROLE_OTHER:
            prev = rt
        elif rt.role == ROLE_SUBJECT and rt.turn.id in keep:
            out.append(
                {
                    "turn_id": rt.turn.id,
                    "text": rt.turn.text,
                    "preceding_client_turn": (
                        {"turn_id": prev.turn.id, "text": prev.turn.text} if prev else None
                    ),
                }
            )
    return out


def _onolys_view(runs: list[RunResult], aggregate: Aggregate) -> dict[str, Any]:
    """Give the coaching model the representative run's scores and counted evidence."""
    run = next(r for r in runs if r.run_index == aggregate.representative_run)
    return {
        "counts": run.counts,
        "instances": [
            {
                "turn_id": i.turn_id,
                "code": i.code,
                "quote": i.quote,
                **({"rationale": i.rationale} if i.rationale else {}),
            }
            for i in run.instances
            if i.counted
        ],
        "globals": {
            k: {"score": g.score, "reason": g.reason, "evidence": [e.quote for e in g.evidence]}
            for k, g in run.globals.items()
        },
        "summaries": {
            k: {
                "value": s.value,
                "label": s.label,
                "reference": s.reference.model_dump() if s.reference else None,
            }
            for k, s in run.summaries.items()
        },
    }


def validate_proposals(
    proposals: list[Proposal], turns: list[dict[str, Any]], items: list[dict[str, Any]],
    rules: ToneRules, keep: int,
) -> tuple[list[Tip], list[dict[str, Any]]]:
    """Valid tips (first `keep`, ranked) and the violations `[{index, code}]` of the rest."""
    item_ids = {i["id"] for i in items}
    by_id = {t["turn_id"]: t["text"] for t in turns}
    valid: list[Tip] = []
    violations: list[dict[str, Any]] = []
    per_item: dict[str, int] = {}
    seen: set[tuple[str, str]] = set()
    for n, p in enumerate(proposals):
        code = None
        text = by_id.get(p.quote.turn_id)
        m = None
        if text is not None and p.quote.text:
            m = locate(text, p.quote.text)
        if len(valid) >= keep:
            break
        if p.item_id not in item_ids:
            code = UNKNOWN_ITEM_CODE
        elif _too_long(p):
            code = FIELD_TOO_LONG_CODE
        elif text is None:
            code = NOT_CLINICIAN_TURN_CODE
        elif m is None:
            code = QUOTE_NOT_FOUND_CODE
        elif not (p.observation.strip() and p.why_it_matters.strip()):
            code = EMPTY_TEXT_CODE
        elif not p.alternative.strip():
            code = ALTERNATIVE_EMPTY_CODE
        elif _sentences(p.alternative) > MAX_ALTERNATIVE_SENTENCES:
            code = ALTERNATIVE_TOO_LONG_CODE
        elif _squash(p.alternative) == _squash(text[m.start : m.end]):
            code = ALTERNATIVE_SAME_AS_QUOTE_CODE
        elif any(
            rules.lint(s) for s in (p.title or "", p.observation, p.alternative, p.why_it_matters)
        ):
            code = TONE_CODE
        elif per_item.get(p.item_id, 0) >= MAX_TIPS_PER_ITEM:
            code = ITEM_LIMIT_CODE
        elif (p.item_id, p.quote.turn_id) in seen:
            code = DUPLICATE_ITEM_TURN_CODE
        if code is not None:
            violation = {"index": n, "code": code}
            if code == FIELD_TOO_LONG_CODE:
                violation["message"] = LIMITS_MESSAGE  # fixed text, no model output
            violations.append(violation)
            continue
        assert m is not None and text is not None
        per_item[p.item_id] = per_item.get(p.item_id, 0) + 1
        seen.add((p.item_id, p.quote.turn_id))
        valid.append(
            Tip(
                title=p.title.strip() or None if p.title is not None else None,
                rank=len(valid) + 1,
                item_id=p.item_id,
                observation=p.observation.strip(),
                quote=TipQuote(
                    turn_id=p.quote.turn_id,
                    start=m.start,
                    end=m.end,
                    text=text[m.start : m.end],
                ),
                alternative=p.alternative.strip(),
                why_it_matters=p.why_it_matters.strip(),
            )
        )
    return valid, violations


def _items_of_protocol(state: State) -> list[dict[str, Any]]:
    """Supply the full scoring catalog so tip checks can reject unknown item IDs."""
    return state.ctx.protocol.data["items"]


async def _propose(state: State, prompt: str, user: dict[str, Any]) -> list[Proposal]:
    """Send coaching instructions and session data, then cap suggestions before validation."""
    ctx = state.ctx
    data = ctx.protocol.data
    prefix = render(
        read_prompt(ctx, prompt, tips=True),
        output_format=output_format(TipsResponse),
        items=items_block(data),
        **{
            f"fewshot_{key.removeprefix('fewshot/').removesuffix('.md')}": value
            for key, value in data.get("fewshot", {}).items() if key.endswith(".md")
        },
        **instruction_variables(data),
    )
    language = language_of(state)
    header = f"## Session\nTranscript language: {'unspecified' if language == 'und' else language}"
    res = await send_cached(
        ctx.llm,
        [prefix, header],
        [Message("system", SYSTEM_MESSAGE), Message("user", json.dumps(user, ensure_ascii=False))],
        TipsResponse,
        model=ctx.model,
        metrics=ctx.metrics,
        deadline=ctx.deadline,
        unit="tips",
    )
    return res.parsed.tips[:MAX_TIPS_PROPOSED]  # the prompt asks for at most 7


@step("llm.tips", reads={"aggregate", "runs", "turns"}, writes={"tips", "tip_warnings"})
async def tips(state: State, prompt: str, keep: int, show: int, report: str) -> State:
    """Validate tips, allowing the report to publish when proposals cannot be obtained."""
    ctx = state.ctx
    ctx.records_before_tips = len(ctx.metrics.records) if ctx.metrics is not None else None
    turns = _clinician_turns(state)
    base = {
        "change_goal": state.request.change_goal,
        "onolys": _onolys_view(state.runs, state.aggregate),
        "clinician_turns": turns,
    }
    items = _items_of_protocol(state)
    rules = load_report_config(ctx.folder / report).tone
    proposals: list[dict[str, Any]] = []
    parsed: list[Proposal] = []
    valid: list[Tip] = []
    violations: list[dict[str, Any]] = []
    for attempt in range(BAD_OUTPUT_RETRIES + 1):
        user = base if attempt == 0 else {**base, "violations": violations}
        try:
            kept = await _propose(state, prompt, user)
        except LLMBadOutput:
            if attempt == BAD_OUTPUT_RETRIES and not parsed:
                return _degraded(state, proposals)
            continue
        except LLMError as exc:
            if is_transient(exc):
                return _degraded(state, proposals)
            status = f", HTTP {exc.http_status}" if exc.http_status is not None else ""
            exc.add_note(f"Tips step failed on route {ctx.model!r} ({type(exc).__name__}{status})")
            raise exc from None
        parsed += kept
        proposals += [p.model_dump() for p in kept]
        valid, violations = validate_proposals(parsed, turns, items, rules, keep)
        if len(valid) >= MIN_TIPS:
            break
    return _validated(state, valid, proposals)


def _validated(state: State, valid: list[Tip], proposals: list[dict[str, Any]]) -> State:
    """Store already validated tips, without repeating quote or tone checks."""
    state.tips = TipsArtifact(valid=valid, proposals=proposals)
    state.tip_warnings = [Warning(code=FEWER_TIPS_CODE)] if len(valid) < MIN_TIPS else []
    return state


@step("tips.validate", reads={"tip_proposals", "turns"}, writes={"tips", "tip_warnings"})
def validate_tips(state: State, keep: int, show: int, report: str) -> State:
    """Validate early model proposals against the selected clinician turns, with no call."""
    parsed = [Proposal.model_validate(p) for p in state.tip_proposals[:MAX_TIPS_PROPOSED]]
    proposals = [p.model_dump() for p in parsed]
    valid, _ = validate_proposals(
        parsed, _clinician_turns(state), _items_of_protocol(state),
        load_report_config(state.ctx.folder / report).tone, keep,
    )
    return _validated(state, valid, proposals)


def _degraded(state: State, proposals: list[dict[str, Any]]) -> State:
    """Keep the report available with a tips failure warning and raw suggestions for audit."""
    state.tips = TipsArtifact(valid=[], proposals=proposals)
    state.tip_warnings = [Warning(code=TIPS_FAILED_CODE)]
    state.ctx.failed_stages.add(STAGE_TIPS)
    return state
