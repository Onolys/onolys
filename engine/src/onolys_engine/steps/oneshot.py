"""One structured-output call, with the evaluation's literal one-shot prompt."""

import hashlib
import json

from onolys_engine.constants import (
    ALTERNATIVE_MAX,
    MAX_TIPS_PROPOSED,
    OBSERVATION_MAX,
    SENTENCE_MAX,
)
from onolys_engine.errors import ConfigError, InputError
from onolys_engine.llm.errors import LLMBadOutput
from onolys_engine.llm.routes import resolve_preset
from onolys_engine.llm.send import send_json
from onolys_engine.llm.types import Message
from onolys_engine.runner import step
from onolys_engine.state import State
from onolys_engine.text_limits import clip

CORE_FOOTER = "Return only JSON matching the schema; never invent quotes, speakers or timestamps"
_TIP_LIMITS = {
    "observation": OBSERVATION_MAX, "alternative": ALTERNATIVE_MAX, "why_it_matters": SENTENCE_MAX,
}


def transcript_lines(turns) -> str:
    """Render source identifiers, speaker labels and only the timestamps present."""
    lines = []
    for turn in turns:
        speaker = f"{turn.speaker}/{turn.role}" if turn.role is not None else turn.speaker
        times = ", ".join(
            f"{name}={value}" for name in ("start_ms", "end_ms")
            if (value := getattr(turn, name)) is not None
        )
        timestamp = f" [{times}]" if times else ""
        lines.append(f"[{turn.id}] {speaker}{timestamp}: {turn.text}")
    return "\n".join(lines)


@step("llm.oneshot", reads={"turns", "request", "span"}, writes={"report", "run_info"})
async def oneshot(state: State, instructions: str, schema: str, max_tokens: int) -> State:
    request, ctx = state.request, state.ctx
    if not request.change_goal:
        raise InputError("One-shot change_goal is required.")
    routes = getattr(ctx.llm, "routes", None)
    if routes is None:
        routes, _ = resolve_preset(request.preset)
    try:
        route = routes[ctx.model]
    except KeyError:
        raise ConfigError(f"unknown LLM route {ctx.model!r}") from None
    instruction_bytes = (ctx.folder / instructions).read_bytes()
    output_schema = json.loads((ctx.folder / schema).read_text(encoding="utf-8"))
    system = f"{instruction_bytes.decode('utf-8').rstrip()}\n\n{CORE_FOOTER}"
    if route.structured_output_mode == "json_object":
        system += "\n\nOutput JSON Schema:\n" + json.dumps(output_schema, sort_keys=True)
    params = {"change_goal": request.change_goal}
    if request.language is not None:
        if not request.language:
            raise InputError("One-shot language must be nonempty when supplied.")
        params["language"] = request.language
    user = "Transcript:\n" + transcript_lines([rt.turn for rt in state.turns])
    user += "\n\nParams:\n" + json.dumps(params, sort_keys=True)
    if ctx.feedback:
        user += "\n\nValidation feedback:\n" + ctx.feedback
    response = await send_json(
        ctx.llm, [Message("system", system), Message("user", user)], output_schema,
        model=ctx.model, metrics=ctx.metrics, max_tokens=max_tokens, deadline=ctx.deadline,
    )
    if not isinstance(response.parsed, dict):
        raise LLMBadOutput("One-shot response must be a JSON object.")
    state.report = response.parsed
    span = request.coded_span
    state.run_info = {
        "span": span.model_dump(exclude_none=True) if span else {
            "start_turn": 0, "end_turn": len(state.transcript.turns),
        },
        "model": response.model,
        "structured_output_mode": route.structured_output_mode,
        "prompt_hashes": {instructions: hashlib.sha256(instruction_bytes).hexdigest()},
    }
    return state


def limit_tips(output: dict) -> dict:
    """Cap the tip list and shorten the model's overlong prose."""
    tips = output.get("tips")
    if not isinstance(tips, list):
        return output
    out = []
    for tip in tips[:MAX_TIPS_PROPOSED]:
        if isinstance(tip, dict):
            tip = {k: clip(v, _TIP_LIMITS[k])[0] if k in _TIP_LIMITS and isinstance(v, str) else v
                   for k, v in tip.items()}
        out.append(tip)
    return {**output, "tips": out}


@step("tips.limit", reads={"report"}, writes={"report"})
def limit(state: State) -> State:
    state.report = limit_tips(state.report)
    return state
