"""`llm.rate_globals`: one call rates every global item of the protocol.

The model sees the selected span (turn ids and text), the change goal and the global
definitions, never counts. It returns per global a score, a reason, evidence quotes and
`poor_practice_cited`. Code then locates each quote in its turn (code-point offsets; unlocatable
ones are dropped with `quote_not_found`), errors on an out-of-scale score and flags thin evidence
with an info-only `insufficient_evidence` diagnostic without changing the model score. Capping
is the next step (`globals.cap`). An invalid response (`LLMBadOutput`) is asked for
again by the client (up to `1 + max_retries` attempts); if it still fails the whole call is made
once more, and if that fails too the run fails. A truncated response is not retried.

Token limits, timeouts, sampling and model choice belong to the route; the step sends none.
"""

import json
from typing import Any

from pydantic import BaseModel, create_model

from onolys_engine.constants import (
    GLOBALS_ROUNDS,
    INSUFFICIENT_EVIDENCE_CODE,
    MAX_CITED,
    QUOTE_NOT_FOUND_CODE,
    SENTENCE_MAX,
    TEXT_TRUNCATED_CODE,
)
from onolys_engine.errors import StepFailed
from onolys_engine.llm import LLMBadOutput, Message, send_cached
from onolys_engine.models.result import Evidence, GlobalScore, ResultWarning
from onolys_engine.runner import step
from onolys_engine.scoring.locate import LOCATE_CFG, locate
from onolys_engine.state import State
from onolys_engine.steps.prepare import language_of
from onolys_engine.steps.prompt import (
    fewshot_block,
    globals_block,
    instruction_variables,
    items_of,
    read,
    render,
    role_label,
)
from onolys_engine.text_limits import clip

SYSTEM_MESSAGE = "Rate the globals for the span in the user message."


def make_response_model(ids: list[str]) -> type[BaseModel]:
    """Response model with one required entry per global id."""
    cited = create_model("Cited", turn_id=(str, ...), quote=(str, ...))
    one = create_model(
        "GlobalRating",
        score=(int, ...),
        reason=(str, ...),
        evidence=(list[cited], ...),  # type: ignore[valid-type]
        poor_practice_cited=(list[cited], ...),  # type: ignore[valid-type]
    )
    holder = create_model("Globals", **{i: (one, ...) for i in ids})  # type: ignore[call-overload]
    return create_model("GlobalsResponse", globals=(holder, ...))


def _prompt_prefixes(state: State, prompt: str, fewshot: str) -> list[str]:
    data, folder = state.ctx.protocol.data, state.ctx.folder
    prefix = render(
        read(folder, prompt),
        globals=globals_block(data),
        fewshot_globals=fewshot_block(data["fewshot"][fewshot]),
        **instruction_variables(data, "globals"),
    )
    language = language_of(state)
    header = [
        "## Session",
        f"Transcript language: {'unspecified' if language == 'und' else language}",
        "Quotes stay in the transcript's language; reasons are in English.",
    ]
    return [prefix, "\n".join(header)]


def _user_message(state: State) -> str:
    data = state.ctx.protocol.data
    return json.dumps(
        {
            "change_goal": state.request.change_goal,
            "turns": [
                {
                    "turn_id": rt.turn.id,
                    "speaker": role_label(data, rt.role),
                    "text": rt.turn.text,
                }
                for rt in state.turns
            ],
        },
        ensure_ascii=False,
    )


def _locate_all(
    item_id: str, cited: list[Any], state: State, warnings: list[ResultWarning]
) -> list[Evidence]:
    by_id = {rt.turn.id: rt.turn for rt in state.turns}
    out: list[Evidence] = []
    for c in cited:
        turn = by_id.get(c.turn_id)
        m = locate(turn.text, c.quote, None, LOCATE_CFG) if turn is not None else None
        if turn is None or m is None:
            warnings.append(
                ResultWarning(
                    code=QUOTE_NOT_FOUND_CODE,
                    item_id=item_id,
                    detail=f"{c.turn_id}: evidence quote dropped",
                )
            )
            continue
        out.append(
            Evidence(turn_id=turn.id, start=m.start, end=m.end, quote=turn.text[m.start : m.end])
        )
    return out


def _rate(item: dict[str, Any], rating: Any, state: State) -> bool:
    """Score one global into `state.scores`; return whether poor practice was cited."""
    iid, scale = item["id"], item["scale"]
    raw = rating.score
    if not scale["min"] <= raw <= scale["max"]:
        raise StepFailed(f"global {iid}: score {raw} outside scale {scale['min']}-{scale['max']}")
    reason, cut = clip(rating.reason, SENTENCE_MAX)
    capped_lists = len(rating.evidence) > MAX_CITED or len(rating.poor_practice_cited) > MAX_CITED
    if cut or capped_lists:
        state.warnings.append(
            ResultWarning(
                code=TEXT_TRUNCATED_CODE,
                severity="info",
                item_id=iid,
                detail="; ".join(
                    ([f"reason cut to {SENTENCE_MAX} characters"] if cut else [])
                    + ([f"quote lists cut to {MAX_CITED} entries"] if capped_lists else [])
                ),
            )
        )
    evidence = _locate_all(iid, rating.evidence[:MAX_CITED], state, state.warnings)
    need = int(item.get("evidence_min", 0))
    if len(evidence) < need:
        state.warnings.append(
            ResultWarning(
                code=INSUFFICIENT_EVIDENCE_CODE,
                severity="info",
                item_id=iid,
                detail=f"{len(evidence)} located evidence quote(s), below evidence minimum {need}",
            )
        )
    poor = bool(_locate_all(iid, rating.poor_practice_cited[:MAX_CITED], state, state.warnings))
    state.scores[iid] = GlobalScore(
        score=raw, source="model", raw_score=raw, reason=reason, evidence=evidence
    )
    return poor


@step("llm.rate_globals", reads={"turns", "request"}, writes={"scores", "poor_practice"})
async def rate_globals(state: State, prompt: str, fewshot: str) -> State:
    """Rate every global of the protocol for one run. Raises `StepFailed` when it cannot be
    trusted."""
    items = items_of(state.ctx.protocol.data, "global")
    state.scores, state.poor_practice = {}, {}
    if not items:
        return state
    ctx = state.ctx
    prefixes = _prompt_prefixes(state, prompt, fewshot)
    messages = [Message("system", SYSTEM_MESSAGE), Message("user", _user_message(state))]
    response_model = make_response_model([i["id"] for i in items])
    for attempt in range(GLOBALS_ROUNDS):
        try:
            res = await send_cached(
                ctx.llm,
                prefixes,
                messages,
                response_model,
                model=ctx.model,
                metrics=ctx.metrics,
                deadline=ctx.deadline,
                unit="globals" if attempt == 0 else "globals-retry",
            )
            break
        except LLMBadOutput as exc:
            if attempt == GLOBALS_ROUNDS - 1:
                raise StepFailed(
                    "globals: invalid or truncated model output after one retry"
                ) from exc
    for item in items:
        rating = getattr(res.parsed.globals, item["id"])
        state.poor_practice[item["id"]] = _rate(item, rating, state)
    return state
