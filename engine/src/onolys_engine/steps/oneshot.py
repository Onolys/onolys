"""One whole-span proposal, verified and scored by the shared MITI steps."""

import json

from onolys_engine.constants import NO_ADDON
from onolys_engine.errors import ConfigError
from onolys_engine.llm import LLMBadOutput, Message, send_json
from onolys_engine.runner import step
from onolys_engine.state import State
from onolys_engine.steps.llm_code import _render_batch, apply_codes, decode_codes
from onolys_engine.steps.llm_globals import apply_globals
from onolys_engine.steps.prepare import language_of
from onolys_engine.steps.prompt import (
    codes_block,
    fewshot_block,
    globals_block,
    items_block,
    items_of,
    output_format,
    read_prompt,
    with_addon,
    render,
)
from onolys_engine.steps.replies import make_oneshot_response_model


@step("llm.oneshot", reads={"turns", "volleys", "request"},
      writes={"instances", "coverage", "scores", "poor_practice", "tip_proposals"})
async def oneshot(state: State, prompt: str, max_tokens: int, on_bad_output: str,
                  max_drop_rate: float, addon: str = NO_ADDON) -> State:
    """Ask once for codes, globals and tips; invalid output fails without recoding."""
    if on_bad_output != "fail":
        raise ConfigError("llm.oneshot requires on_bad_output: fail")
    ctx, data = state.ctx, state.ctx.protocol.data
    model = make_oneshot_response_model(
        [i["id"] for i in items_of(data, "count")],
        [i["id"] for i in items_of(data, "global")],
    )
    system = with_addon(ctx, render(
        read_prompt(ctx, prompt), codes=codes_block(data), globals=globals_block(data),
        items=items_block(data),
        disclaimer=data["instructions"]["disclaimer"],
        **{f"{kind}_rules": data["instructions"][f"{kind}_rules"]
           for kind in ("coding", "globals", "tips")},
        fewshot_code=fewshot_block(data["fewshot"]["fewshot/code.json"]),
        fewshot_globals=fewshot_block(data["fewshot"]["fewshot/globals.json"]),
        fewshot_tips=data["fewshot"]["fewshot/tips.md"],
        output_format=output_format(model),
    ))
    payload = _render_batch(state.turns, state.volleys, 6, whole_span=True)
    payload.update(change_goal=state.request.change_goal, language=language_of(state))
    response = await send_json(
        ctx.llm, [Message("system", system),
                  Message("user", json.dumps(payload, ensure_ascii=False))], model,
        model=ctx.model, metrics=ctx.metrics, max_tokens=max_tokens, deadline=ctx.deadline,
        unit="oneshot", retry_bad_output=False,
    )
    attempt = decode_codes(response.parsed, state.volleys, [
        t["text"] for t in payload["turns"] if "volley_id" not in t
    ])
    if attempt.total and attempt.dropped / attempt.total > max_drop_rate:
        raise LLMBadOutput("oneshot: too many utterance quotes could not be located")
    apply_codes(state, [attempt])
    apply_globals(state, response.parsed)
    state.tip_proposals = [p.model_dump() for p in response.parsed.tips]
    ctx.mark_warm()
    return state
