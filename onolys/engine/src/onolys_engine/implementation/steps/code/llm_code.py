"""`llm.code_batches`: the model proposes utterances and codes, code verifies them.

Volleys or parts are sent in batches. The first batch goes alone, so later batches and runs can
read the prompt cache it wrote. A truncated or invalid response (`LLMBadOutput`) halves the batch
and retries each half once. Part replies must cover the batch ids exactly.

In volley mode each quote is located inside its volley's turn text. Unlocatable or overlapping
utterances are dropped with a warning. Context-only quotes do not affect the retry rate.
Dropping more than `max_drop_rate` of the remaining utterances retries the batch once, then the
run fails. Rules and counting run afterwards (`rules.apply`, `score.count`).

With `batch: {volleys: all}` every volley goes in one request. `on_bad_output: fail` disables
schema retries, drop retries and halving; MITI retains the retry behaviour above.
Token limits, timeouts, sampling and model choice belong to the route; the step sends none.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import EllipsisType
from typing import Any, Literal, cast

from pydantic import BaseModel

from onolys_engine.implementation.core.runner import step
from onolys_engine.implementation.core.state import Part, RoleTurn, State, Volley
from onolys_engine.implementation.core.transcript_v1 import TranscriptTurn
from onolys_engine.implementation.llm import (
    LLMBadOutput,
    LLMClient,
    Message,
    MetricsCollector,
    send_cached,
)
from onolys_engine.implementation.llm.calls import warm_then_fanout
from onolys_engine.implementation.scoring.coverage import coverage
from onolys_engine.implementation.scoring.locate import locate
from onolys_engine.implementation.scoring.result import Instance, ResultWarning
from onolys_engine.implementation.steps.code.part_prompt import render_part_turn
from onolys_engine.implementation.steps.common.prompt import (
    codes_block,
    fewshot_block,
    instruction_variables,
    items_of,
    output_format,
    read_prompt,
    render,
)
from onolys_engine.implementation.steps.common.replies import (
    make_code_response_model,
    make_part_response_model,
)
from onolys_engine.implementation.steps.prepare.prepare import language_of
from onolys_engine.implementation.utils.constants import (
    BAD_OUTPUT_RETRIES,
    CONTEXT_QUOTE_CODE,
    COVERAGE_GAP_CODE,
    COVERAGE_GAP_WORDS,
    OVERLAP_CODE,
    QUOTE_NOT_FOUND_CODE,
    ROLE_SUBJECT,
    SENTENCE_MAX,
    TEXT_TRUNCATED_CODE,
    UNCODED,
)
from onolys_engine.implementation.utils.errors import ConfigError, StepFailed
from onolys_engine.implementation.utils.text_limits import clip

SYSTEM_MESSAGE = "Code the clinician volleys in the user message."
PART_SYSTEM_MESSAGE = "Code the clinician parts in the user message."

type _Batch = list[Volley] | list[Part]


@dataclass(frozen=True)
class _Prompt:
    """Everything shared by all batches of a run (so cache prefixes are byte-identical)."""

    prefixes: list[str]
    response_model: type[BaseModel]
    system_message: str


def _prompt_prefix(state: State, prompt: str, fewshot: str, *, schema: str) -> str:
    """Fill the coding template with definitions, the reply format and example answers."""
    ctx = state.ctx
    data = ctx.protocol.data
    part_examples = ctx.part_fewshot
    framing = render(
        read_prompt(ctx, prompt),
        output_format=schema,
        codes=codes_block(data),
        fewshot_code=(
            fewshot_block(data["fewshot"][fewshot], name=fewshot) if part_examples is None else ""
        ),
        **instruction_variables(data),
    )
    return f"{framing}\n\n{part_examples}" if part_examples else framing


def _prompt(state: State, prompt: str, fewshot: str, *, part_mode: bool) -> _Prompt:
    """Share session details across calls and choose the reply shape for parts or volleys."""
    data = state.ctx.protocol.data
    codes = [i["id"] for i in items_of(data, "count")]
    make_response_model = make_part_response_model if part_mode else make_code_response_model
    response_model = make_response_model(codes)
    prefix = _prompt_prefix(state, prompt, fewshot, schema=output_format(response_model))
    language = language_of(state)
    header = [
        "## Session",
        f"Transcript language: {'unspecified' if language == 'und' else language}",
    ]
    if state.request.change_goal:
        header.append(f"Change goal: {state.request.change_goal}")
    if not part_mode:
        header.append("Quotes stay in the transcript's language; rationales are in English.")
    system_message = PART_SYSTEM_MESSAGE if part_mode else SYSTEM_MESSAGE
    return _Prompt([prefix, "\n".join(header)], response_model, system_message)


def render_batch(
    turns: list[RoleTurn], batch: _Batch, context_turns: int, *,
    parts: list[Part] | None = None, whole_span: bool = False,
) -> dict:
    """Show recent read-only turns, then the selected batch in conversation order."""
    owned: dict[str, str] = {}
    active_ids: set[str] = set()
    active_turn_parts: dict[str, list[Part]] = defaultdict(list)
    if batch and isinstance(batch[0], Part):
        assert parts is not None
        active = cast(list[Part], batch)
        active_ids = {part.id for part in active}
        active_turns = {part.turn_id for part in active}
        for part in parts:
            if part.turn_id in active_turns:
                active_turn_parts[part.turn_id].append(part)
    else:
        owned = {t.id: v.id for v in cast(list[Volley], batch) for t in v.turns}
    positions = [
        i for i, rt in enumerate(turns) if rt.turn.id in owned or rt.turn.id in active_turn_parts
    ]
    first, last = (0, len(turns) - 1) if whole_span else (positions[0], positions[-1])

    def text(rt: RoleTurn) -> dict[str, str]:
        return {**({"turn_id": rt.turn.id} if whole_span else {}),
                "speaker": "clinician" if rt.role == ROLE_SUBJECT else "client",
                "text": rt.turn.text}

    def batch_turn(rt: RoleTurn) -> dict:
        turn_id = rt.turn.id
        if turn_id in active_turn_parts:
            return render_part_turn(active_turn_parts[turn_id], active_ids)
        return {**text(rt), **({"volley_id": owned[turn_id]} if turn_id in owned else {})}

    return {
        "context": [text(rt) for rt in turns[max(0, first - context_turns):first]],
        "turns": [batch_turn(rt) for rt in turns[first:last + 1]],
    }


@dataclass
class _Attempt:
    # per volley id: located instances (without final ids) in text order
    """Keeps located utterances by volley with warnings and counts of dropped quotes."""
    by_volley: dict[str, list[Instance]]
    warnings: list[ResultWarning]
    total: int
    dropped: int


@dataclass
class _PartAttempt:
    """Pairs each submitted segment with its assigned code or no code."""
    parts: list[Part]
    codes: list[str | None]


type _BatchAttempt = _Attempt | _PartAttempt


def _locate_volley(
    volley: Volley, utterances: list[Any], batch: list[Volley], context_texts: list[str]
) -> tuple[list[Instance], list[ResultWarning]]:
    """Locate utterances in text order inside the volley's turns, never across a turn boundary."""
    out: list[Instance] = []
    warns: list[ResultWarning] = []
    ti, cursor = 0, 0  # current turn index and end of the previous utterance in it
    for u in utterances:
        found: tuple[int, int, int] | None = None  # turn index, start, end
        for j in range(ti, len(volley.turns)):
            base = cursor if j == ti else 0
            m = locate(volley.turns[j].text[base:], u.quote)
            if m is not None:
                found = (j, base + m.start, base + m.end)
                break
        if found is None:
            seen_earlier = (ti > 0 or cursor > 0) and any(
                locate(t.text, u.quote) is not None for t in volley.turns
            )
            code = OVERLAP_CODE if seen_earlier else QUOTE_NOT_FOUND_CODE
            if not seen_earlier:
                in_context = any(
                    locate(text, u.quote) is not None for text in context_texts
                )
                # Search other owned turns only for a context candidate. They cannot
                # supply an anchor, but a same-batch quote is still a real drop.
                if in_context and not any(
                    locate(t.text, u.quote) is not None
                    for other in batch if other.id != volley.id for t in other.turns
                ):
                    code = CONTEXT_QUOTE_CODE
            warns.append(ResultWarning(code=code, detail=f"{volley.id}: utterance dropped"))
            continue
        j, start, end = found
        turn: TranscriptTurn = volley.turns[j]
        ti, cursor = j, end
        coded = u.code is not None
        out.append(
            Instance(
                id="",
                volley_id=volley.id,
                turn_id=turn.id,
                start=start,
                end=end,
                start_ms=turn.start_ms,
                end_ms=turn.end_ms,
                quote=turn.text[start:end],
                code=u.code,
                counted=coded,
                uncounted_reason=None if coded else UNCODED,
                rationale=u.rationale,
            )
        )
    return out, warns


def decode_codes(response: Any, batch: list[Volley], context_texts: list[str]) -> _Attempt:
    """Check volley coverage and locate the proposed quotes, without another call."""
    by_id = {v.id: v for v in batch}
    returned = [vo.volley_id for vo in response.volleys]
    if sorted(returned) != sorted(by_id):  # missing, duplicate or unknown volley ids
        missing = sorted(set(by_id) - set(returned))
        extra = sorted({i for i in returned if i not in by_id})
        dupes = sorted({i for i in returned if returned.count(i) > 1})
        raise LLMBadOutput(
            f"incomplete volley coverage: missing={missing} unknown={extra} duplicate={dupes}"
        )
    by_volley: dict[str, list[Instance]] = {}
    warnings: list[ResultWarning] = []
    total = dropped = 0
    for vo in response.volleys:
        total += len(vo.utterances)
        volley = by_id[vo.volley_id]
        insts, warns = _locate_volley(volley, vo.utterances, batch, context_texts)
        by_volley.setdefault(volley.id, []).extend(insts)
        warnings += warns
        context_drops = sum(w.code == CONTEXT_QUOTE_CODE for w in warns)
        total -= context_drops
        dropped += len(warns) - context_drops
    truncated = 0
    for insts in by_volley.values():
        for inst in insts:
            inst.rationale, cut = clip(inst.rationale, SENTENCE_MAX)
            truncated += cut
    if truncated:  # not a drop: kept out of the drop-rate arithmetic above
        warnings.append(ResultWarning(
            code=TEXT_TRUNCATED_CODE, severity="info",
            detail=f"{truncated} rationale(s) cut to {SENTENCE_MAX} characters",
        ))
    return _Attempt(by_volley, warnings, total, dropped)


def decode_part_codes(response: Any, batch: list[Part]) -> list[str | None]:
    """Check exact part coverage and return the codes in the order sent."""
    expected = Counter(part.id for part in batch)
    returned = Counter(item.id for item in response.parts)
    if returned != expected:
        missing = sorted(expected - returned)
        unknown = len(returned.keys() - expected.keys())
        duplicate = sum(n > 1 for n in returned.values())
        raise LLMBadOutput(
            f"incomplete part coverage: missing={missing} unknown={unknown} duplicate={duplicate}"
        )
    by_id = {item.id: item.code for item in response.parts}
    return [by_id[part.id] for part in batch]


def instance_from_part(part: Part, code: str | None) -> Instance:
    """Build evidence from a part's exact transcript span before assigning instance ids."""
    return Instance(
        id="",
        volley_id=part.volley_id,
        turn_id=part.turn_id,
        start=part.start,
        end=part.end,
        quote=part.text,
        code=code,
        counted=code is not None,
        uncounted_reason=UNCODED if code is None else None,
        rationale="",
    )


class _Pass:
    """Shares model settings and transcript context across requests in one coding run."""
    def __init__(
        self, client: LLMClient, prompt: _Prompt, model: str, max_drop_rate: float | None,
        metrics: MetricsCollector | None, deadline: float | None,
        turns: list[RoleTurn], context_turns: int, on_bad_output: str,
        *, parts: list[Part] | None = None,
    ) -> None:
        self.turns, self.context_turns = turns, context_turns
        self.parts = parts
        self.fail_on_bad_output = on_bad_output == "fail"
        self.client, self.prompt, self.model = client, prompt, model
        self.max_drop_rate, self.metrics, self.deadline = max_drop_rate, metrics, deadline

    async def _attempt(self, batch: _Batch) -> _BatchAttempt:
        """Send the selected turns for coding and decode the reply against the submitted text."""
        payload = render_batch(self.turns, batch, self.context_turns, parts=self.parts)
        res = await send_cached(
            self.client,
            self.prompt.prefixes,
            [Message("system", self.prompt.system_message),
             Message("user", json.dumps(payload, ensure_ascii=False))],
            self.prompt.response_model,
            model=self.model,
            metrics=self.metrics,
            deadline=self.deadline,
            unit=f"{batch[0].id}-{batch[-1].id}",
            retry_bad_output=not self.fail_on_bad_output,
        )
        if isinstance(batch[0], Part):
            parts = cast(list[Part], batch)
            try:
                return _PartAttempt(parts, decode_part_codes(res.parsed, parts))
            except LLMBadOutput as exc:
                res.reject("part_coverage", exc)
                raise

        context_texts = [t["text"] for t in payload["context"]] + [
            t["text"] for t in payload["turns"] if "volley_id" not in t
        ]
        try:
            attempt = decode_codes(res.parsed, cast(list[Volley], batch), context_texts)
        except LLMBadOutput as exc:
            res.reject("volley_coverage", exc)
            raise
        rate = self.max_drop_rate
        if rate is not None and attempt.total and attempt.dropped / attempt.total > rate:
            res.reject(f"quote_drop_rate: {attempt.dropped}/{attempt.total}, limit={rate}")
        return attempt

    async def _checked(self, batch: _Batch) -> _BatchAttempt:
        """One call; over the drop rate -> one more call of the same batch; still over -> fail."""
        rate = self.max_drop_rate
        for _ in range(BAD_OUTPUT_RETRIES + 1):
            a = await self._attempt(batch)
            if (isinstance(a, _PartAttempt) or rate is None
                    or a.total == 0 or a.dropped / a.total <= rate):
                return a
        raise StepFailed(
            f'batch {batch[0].id}-{batch[-1].id}: {a.dropped} of {a.total} utterances dropped after one retry'  # noqa: E501
        )

    async def batch(self, batch: _Batch) -> list[_BatchAttempt]:
        """On bad model output, halve the work or retry a lone unit unless set to fail."""
        if self.fail_on_bad_output:
            attempt = await self._attempt(batch)
            if (isinstance(attempt, _Attempt) and self.max_drop_rate is not None
                    and attempt.total and attempt.dropped / attempt.total > self.max_drop_rate):
                raise LLMBadOutput("too many utterance quotes could not be located")
            return [attempt]
        try:
            return [await self._checked(batch)]
        except LLMBadOutput:
            if len(batch) == 1:  # nothing to halve: retry the single unit once
                return [await self._once(batch)]
            mid = len(batch) // 2
            return [await self._once(batch[:mid]), await self._once(batch[mid:])]

    async def _once(self, part: _Batch) -> _BatchAttempt:
        """Retry the smaller group and report unusable output as a coding step failure."""
        try:
            return await self._checked(part)
        except LLMBadOutput as exc:
            raise StepFailed(
                f"batch {part[0].id}-{part[-1].id}: invalid model output after halving"
            ) from exc


def _parse_batch(batch: object) -> tuple[Literal["volleys", "parts"], int | Literal["all"]]:
    """Read the unit and limit from a one-key batch setting."""
    if isinstance(batch, Mapping) and len(batch) == 1:
        unit, limit = next(iter(batch.items()))
        if unit == "volleys" and limit == "all":
            return "volleys", "all"
        if type(limit) is int and limit > 0:
            if unit == "volleys":
                return "volleys", limit
            if unit == "parts":
                return "parts", limit
    raise ConfigError(
        "llm.code_batches batch must be {volleys: N}, {volleys: all}, or {parts: N}, where N is a positive integer"  # noqa: E501
    )


def batch_settings(
    batch: object, *, part_mode: bool, max_drop_rate: object = ...,
    on_bad_output: object = "halve",
) -> tuple[Literal["volleys", "parts"], int | Literal["all"], float | None]:
    """Validate the unit, size, quote drop limit and error policy for the coding mode."""
    unit, limit = _parse_batch(batch)
    if part_mode:
        if on_bad_output != "halve":
            raise ConfigError("llm.code_batches on_bad_output must be halve in part mode")
        if max_drop_rate is not ...:
            raise ConfigError("llm.code_batches max_drop_rate is not allowed in part mode")
        return unit, limit, None
    if on_bad_output not in ("halve", "fail"):
        raise ConfigError("llm.code_batches on_bad_output must be halve or fail")
    if unit == "parts":
        raise ConfigError("llm.code_batches batch {parts: N} requires part mode")
    if max_drop_rate is ...:
        raise ConfigError("llm.code_batches max_drop_rate is required in volley mode")
    if not isinstance(max_drop_rate, (int, float)):
        raise ConfigError("llm.code_batches max_drop_rate must be a number")
    return unit, limit, max_drop_rate


def _chunks[T](items: list[T], limit: int | Literal["all"]) -> list[list[T]]:
    """Split consecutive items to the size limit or keep a nonempty list whole."""
    if limit == "all":
        return [items] if items else []
    return [items[i : i + limit] for i in range(0, len(items), limit)]


def _build_batches(
    state: State, unit: Literal["volleys", "parts"], limit: int | Literal["all"],
    *, part_mode: bool,
) -> list[_Batch]:
    """Group coding units in order, keeping parts from the same volley together as needed."""
    if unit == "parts":
        return list(_chunks(state.parts, limit))

    volley_batches = _chunks(state.volleys, limit)
    if not part_mode:
        return list(volley_batches)

    parts_by_volley: dict[str, list[Part]] = defaultdict(list)
    for part in state.parts:
        parts_by_volley[part.volley_id].append(part)
    part_batches = [
        [part for volley in batch for part in parts_by_volley[volley.id]]
        for batch in volley_batches
    ]
    return [batch for batch in part_batches if batch]


def check_batch_with(with_: Mapping[str, Any], *, part_mode: bool) -> None:
    """Load check of `llm.code_batches`'s `with:` against the combination's segment."""
    batch_settings(
        with_["batch"], part_mode=part_mode, max_drop_rate=with_.get("max_drop_rate", ...),
        on_bad_output=with_.get("on_bad_output", "halve"),
    )


@step("llm.code_batches", reads={"turns", "volleys", "parts", "request"},
      writes={"instances"}, needs={"volleys"}, coder=True, check_with=check_batch_with)
async def code_batches(
    state: State, prompt: str, fewshot: str, batch: Mapping[str, object],
    context_turns: int, max_drop_rate: float | EllipsisType = ...,
    on_bad_output: str = "halve",
) -> State:
    """Code one run and mark the cache warm when its first batch returns."""
    ctx = state.ctx
    allowed_pipeline = ctx.allowed_pipeline
    part_mode = allowed_pipeline is not None and allowed_pipeline.segment == "parts"
    unit, limit, drop_rate = batch_settings(
        batch, part_mode=part_mode, max_drop_rate=max_drop_rate, on_bad_output=on_bad_output,
    )
    runner = _Pass(
        ctx.llm, _prompt(state, prompt, fewshot, part_mode=part_mode),
        ctx.model, drop_rate, ctx.metrics, ctx.deadline, state.turns, context_turns, on_bad_output,
        parts=state.parts if part_mode else None,
    )
    batches = _build_batches(state, unit, limit, part_mode=part_mode)
    if not batches:
        ctx.mark_warm()
        return state

    async def warm_call() -> list[_BatchAttempt]:
        out = await runner.batch(batches[0])
        ctx.mark_warm()
        return out

    first, rest = await warm_then_fanout(
        warm_call, [(lambda b=b: runner.batch(b)) for b in batches[1:]]
    )
    attempts = [a for group in [first, *rest] for a in group]
    return apply_codes(state, attempts)


def apply_codes(state: State, attempts: Sequence[_BatchAttempt]) -> State:
    """Store verified instances and their coverage in transcript order."""
    by_volley: dict[str, list[Instance]] = defaultdict(list)
    for attempt in attempts:
        if isinstance(attempt, _PartAttempt):
            for part, code in zip(attempt.parts, attempt.codes, strict=True):
                by_volley[part.volley_id].append(instance_from_part(part, code))
        else:
            for volley_id, batch_instances in attempt.by_volley.items():
                by_volley[volley_id].extend(batch_instances)
            state.warnings.extend(attempt.warnings)
    instances: list[Instance] = []
    for v in state.volleys:
        for inst in by_volley.get(v.id, []):
            inst.id = f"i{len(instances) + 1}"
            instances.append(inst)
    state.instances = instances
    for row in coverage(state.volleys, instances)["volleys"]:
        if row["clinician_words"] >= COVERAGE_GAP_WORDS and not by_volley.get(row["volley_id"]):
            state.warnings.append(ResultWarning(
                code=COVERAGE_GAP_CODE,
                severity="info",
                detail=f"{row['volley_id']}: {row['clinician_words']} clinician words with no located utterance",  # noqa: E501
            ))
    return state
