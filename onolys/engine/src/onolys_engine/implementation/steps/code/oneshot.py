"""One whole-span proposal, verified and scored by the shared MITI steps."""

import json
from collections.abc import Mapping

from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.state import State
from onolys_engine.implementation.llm import LLMBadOutput, Message, send_json
from onolys_engine.implementation.steps.code.llm_code import apply_codes, decode_codes, render_batch
from onolys_engine.implementation.steps.code.llm_globals import apply_globals
from onolys_engine.implementation.steps.common.prompt import (
    codes_block,
    fewshot_block,
    globals_block,
    instruction_variables,
    items_block,
    items_of,
    output_format,
    read_prompt,
    render,
)
from onolys_engine.implementation.steps.common.replies import make_oneshot_response_model
from onolys_engine.implementation.steps.prepare.prepare import language_of
from onolys_engine.implementation.utils.constants import WHOLE_SPAN_CONTEXT_TURNS


@step("llm.oneshot", reads={"turns", "volleys", "request"},
      writes={"instances", "scores", "poor_practice", "tip_proposals"}, coder=True)
async def oneshot(
    state: State, prompt: str, fewshot: Mapping[str, str], max_tokens: int, max_drop_rate: float,
) -> State:
    """Ask once for codes, globals and tips; invalid output fails without recoding."""
    ctx, data = state.ctx, state.ctx.protocol.data
    model = make_oneshot_response_model(
        [i["id"] for i in items_of(data, "count")],
        [i["id"] for i in items_of(data, "global")],
    )
    system = render(
        read_prompt(ctx, prompt), codes=codes_block(data), globals=globals_block(data),
        items=items_block(data),
        **instruction_variables(data),
        fewshot_code=fewshot_block(data["fewshot"][fewshot["code"]], name=fewshot["code"]),
        fewshot_globals=fewshot_block(data["fewshot"][fewshot["globals"]], name=fewshot["globals"]),
        fewshot_tips=data["fewshot"][fewshot["tips"]],
        output_format=output_format(model),
    )
    payload = render_batch(state.turns, state.volleys, WHOLE_SPAN_CONTEXT_TURNS, whole_span=True)
    payload.update(change_goal=state.request.change_goal, language=language_of(state))
    response = await send_json(
        ctx.llm, [Message("system", system),
                  Message("user", json.dumps(payload, ensure_ascii=False))], model,
        model=ctx.model, metrics=ctx.metrics, max_tokens=max_tokens, deadline=ctx.deadline,
        unit="oneshot", retry_bad_output=False,
    )
    try:
        attempt = decode_codes(response.parsed, state.volleys, [
            t["text"] for t in payload["turns"] if "volley_id" not in t
        ])
    except LLMBadOutput as exc:
        response.reject("volley_coverage", exc)
        raise
    if attempt.total and attempt.dropped / attempt.total > max_drop_rate:
        response.reject(
            f"quote_drop_rate: {attempt.dropped}/{attempt.total}, limit={max_drop_rate}"
        )
        raise LLMBadOutput("oneshot: too many utterance quotes could not be located")
    apply_codes(state, [attempt])
    apply_globals(state, response.parsed)
    state.tip_proposals = [p.model_dump() for p in response.parsed.tips]
    ctx.mark_warm()
    return state
