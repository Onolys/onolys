"""`llm.judge_reflections`: a focused second look at Simple vs Complex Reflection.

The code pass codes many complex reflections as simple. This step sends every utterance it
coded as a reflection, each with the client's words before it, the clinician's whole turn and
the client's reply after it, to one call. The call names the manual's complex-reflection markers
it finds and then labels each item `sr` or `cr` (manual pp. 20-22: `sr` when undecided). Code
then only switches `sr` <-> `cr` on the existing, located instances: quotes, other codes and
volleys never change. A switched instance takes the judge's reason as its rationale.

An invalid response (`LLMBadOutput`) is asked for again once; if it still fails the run fails.
Token limits, timeouts, sampling and model choice belong to the route; the step sends none.
"""

import json
from typing import Any

from pydantic import BaseModel

from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.state import State
from onolys_engine.implementation.llm import LLMBadOutput, Message, send_cached
from onolys_engine.implementation.scoring.result import Instance, ResultWarning
from onolys_engine.implementation.steps.common.prompt import (
    codes_block,
    instruction_variables,
    output_format,
    read_prompt,
    render,
)
from onolys_engine.implementation.steps.common.replies import make_reflections_response_model
from onolys_engine.implementation.utils.constants import (
    REFLECTION_CLIENT_TURNS_BEFORE,
    REFLECTION_JUDGMENT_MISSING_CODE,
    REFLECTION_ROUNDS,
    REFLECTION_WORDS_AFTER,
    REFLECTION_WORDS_BEFORE,
    ROLE_SUBJECT,
    SENTENCE_MAX,
    TEXT_TRUNCATED_CODE,
)
from onolys_engine.implementation.utils.errors import StepFailed
from onolys_engine.implementation.utils.text_limits import clip

SYSTEM_MESSAGE = "Decide Simple vs Complex Reflection for each item in the user message."
NO_MARKER_REASON = "No complex-reflection marker applies; simple by the manual's default (p. 22)."


def _words(text: str, limit: int, *, last: bool) -> str:
    """Trim context at either end and keep the original spacing if nothing is cut."""
    words = text.split()
    if len(words) <= limit:
        return text
    return " ".join(words[-limit:] if last else words[:limit])


def _items(state: State, reflections: list[Instance]) -> list[dict]:
    """Each reflection with the read-only text around its turn, in conversation order."""
    position = {rt.turn.id: i for i, rt in enumerate(state.turns)}
    items = []
    for n, inst in enumerate(reflections):
        k = position[inst.turn_id]
        before = [rt.turn.text for rt in state.turns[:k] if rt.role != ROLE_SUBJECT]
        after = next(
            (rt.turn.text for rt in state.turns[k + 1:] if rt.role != ROLE_SUBJECT), ""
        )
        items.append({
            "item": n,
            "client_before": _words(" ".join(before[-REFLECTION_CLIENT_TURNS_BEFORE:]),
                                    REFLECTION_WORDS_BEFORE, last=True),
            "clinician_turn": state.turns[k].turn.text,
            "reflection": inst.quote,
            "client_after": _words(after, REFLECTION_WORDS_AFTER, last=False),
        })
    return items


def _prefix(state: State, prompt: str, group: list[str], model: type[BaseModel]) -> str:
    """Fill the judging instructions with the selected code definitions and reply format."""
    data = state.ctx.protocol.data
    return render(
        read_prompt(state.ctx, prompt),
        output_format=output_format(model),
        codes=codes_block(data, group),
        **instruction_variables(data),
    )


@step("llm.judge_reflections", reads={"turns", "instances"}, writes={"instances", "warnings"})
async def judge_reflections(state: State, prompt: str, group: str) -> State:
    """Re-decide sr vs cr for this run's reflections. Raises `StepFailed` when the reply cannot
    be trusted after one more call."""
    codes = list(state.ctx.protocol.data["groups"][group])
    reflections = [i for i in state.instances if i.code in codes]
    if not reflections:
        return state
    model = make_reflections_response_model(codes)
    ctx = state.ctx
    user = json.dumps({"items": _items(state, reflections)}, ensure_ascii=False)
    messages = [Message("system", SYSTEM_MESSAGE), Message("user", user)]
    for attempt in range(REFLECTION_ROUNDS):
        try:
            res = await send_cached(
                ctx.llm, [_prefix(state, prompt, codes, model)], messages, model,
                model=ctx.model, metrics=ctx.metrics, deadline=ctx.deadline,
                unit="reflections" if attempt == 0 else "reflections-retry",
            )
            break
        except LLMBadOutput as exc:
            if attempt == REFLECTION_ROUNDS - 1:
                raise StepFailed("reflections: invalid model output after one retry") from exc
    return apply_judgements(state, reflections, res.parsed)


def apply_judgements(
    state: State, reflections: list[Instance], response: Any
) -> State:
    """Switch sr <-> cr where the judge disagrees; items it skipped keep their code."""
    verdicts = {j.item: j for j in response.items}
    changed: dict[int, Instance] = {}
    omitted = 0
    for n, inst in enumerate(reflections):
        verdict = verdicts.get(n)
        if verdict is None:
            omitted += 1
            continue
        if verdict.label == inst.code:
            continue
        reason = verdict.markers[0].reason if verdict.markers else NO_MARKER_REASON
        rationale, truncated = clip(reason, SENTENCE_MAX)
        if truncated:
            state.warnings.append(ResultWarning(
                code=TEXT_TRUNCATED_CODE, severity="info", item_id=verdict.label,
                detail=f"Reflection reason cut to {SENTENCE_MAX} characters",
            ))
        changed[id(inst)] = inst.model_copy(update={"code": verdict.label, "rationale": rationale})
    if omitted:
        state.warnings.append(ResultWarning(
            code=REFLECTION_JUDGMENT_MISSING_CODE,
            detail=f"Reflection judge omitted {omitted} item(s). Their original codes were kept.",
        ))
    state.instances = [changed.get(id(i), i) for i in state.instances]
    return state
