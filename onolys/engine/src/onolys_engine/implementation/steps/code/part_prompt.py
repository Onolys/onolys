"""Part prompt turns and conversion of the protocol's quoted coding examples."""

import json
from collections import defaultdict
from typing import Any, Literal, NotRequired, TypedDict

from pydantic import TypeAdapter, ValidationError

from onolys_engine.implementation.core.state import Part
from onolys_engine.implementation.scoring.locate import Match, locate
from onolys_engine.implementation.steps.common.prompt import fewshot_block, items_of
from onolys_engine.implementation.steps.common.replies import make_code_response_model
from onolys_engine.implementation.steps.segment.segment import split_parts
from onolys_engine.implementation.utils.errors import ConfigError


class _Turn(TypedDict):
    """One speaker's example text, with a volley ID only for turns to code."""
    speaker: Literal["clinician", "client"]
    text: str
    volley_id: NotRequired[str]


class _Input(TypedDict):
    """An example with read-only context followed by the exchange to code."""
    context: list[_Turn]
    turns: list[_Turn]


_EXAMPLE_INPUT = TypeAdapter(_Input)


def render_part_turn(parts: list[Part], active_ids: set[str]) -> dict:
    """Show all parts of an active clinician turn, marking the ones to code."""
    return {
        "speaker": "clinician",
        "parts": [
            {**({"id": part.id} if part.id in active_ids else {}), "text": part.text}
            for part in parts
        ],
    }


def _quoted_part(turns: list[tuple[str, list[Part]]], quote: str) -> Part:
    """Require one unambiguous, non-fuzzy match covering an entire segmented part."""
    located: tuple[list[Part], Match] | None = None
    for text, parts in turns:
        match = locate(text, quote)
        if match is None or match.tier == "fuzzy":
            continue
        if match.occurrences > 1 or located is not None:
            raise ConfigError(f"ambiguous quote {quote!r} matches more than once")
        located = parts, match
    if located is not None:
        parts, match = located
        for part in parts:
            if (part.start, part.end) == (match.start, match.end):
                return part
    raise ConfigError(f"quote {quote!r} does not match a complete part")


def _convert_example(payload: _Input, reply: Any) -> dict:
    """Split example turns and replace coded quotes with matching part IDs."""
    context = [{"speaker": t["speaker"], "text": t["text"]} for t in payload["context"]]
    turns: list[dict] = []
    parts: list[Part] = []
    by_volley: dict[str, list[tuple[str, list[Part]]]] = defaultdict(list)
    for n, turn in enumerate(payload["turns"], start=len(context) + 1):
        volley = turn.get("volley_id")
        if volley is None:
            turns.append({"speaker": turn["speaker"], "text": turn["text"]})
            continue
        if turn["speaker"] != "clinician":
            raise ConfigError(f"volley {volley!r} contains a client turn")
        split = split_parts(turn["text"], str(n), n, volley)
        turns.append(render_part_turn(split, {p.id for p in split}))
        parts.extend(split)
        by_volley[volley].append((turn["text"], split))

    volley_ids = [volley.volley_id for volley in reply.volleys]
    if sorted(volley_ids) != sorted(by_volley):
        raise ConfigError("output volley ids must match the input volley ids exactly")
    codes: dict[str, str | None] = {}
    for volley in reply.volleys:
        for utterance in volley.utterances:
            try:
                part = _quoted_part(by_volley[volley.volley_id], utterance.quote)
            except ConfigError as exc:
                raise ConfigError(f"volley {volley.volley_id!r}: {exc}") from exc
            if part.id in codes:
                raise ConfigError(f"more than one quote maps to part {part.id}")
            codes[part.id] = utterance.code
    return {
        "input": {"context": context, "turns": turns},
        "output": {"parts": [{"id": part.id, "code": codes.get(part.id)} for part in parts]},
    }


def load_part_fewshot(data: dict[str, Any], name: str) -> str:
    """Render id-based examples from a protocol source such as `fewshot/code.json`."""
    try:
        examples = json.loads(data["fewshot"][name])
    except (KeyError, json.JSONDecodeError, TypeError) as exc:
        raise ConfigError(f"{name}: cannot read quoted few-shot examples: {exc}") from exc
    if not isinstance(examples, list):
        raise ConfigError(f"{name}: expected a list of quoted few-shot examples")

    model = make_code_response_model([item["id"] for item in items_of(data, "count")])
    converted = []
    for n, example in enumerate(examples, 1):
        try:
            payload = _EXAMPLE_INPUT.validate_python(example["input"])
            reply = model.model_validate(example["output"])
            converted.append(_convert_example(payload, reply))
        except (ConfigError, KeyError, TypeError, ValidationError) as exc:
            raise ConfigError(f"{name} example {n}: {exc}") from exc
    return fewshot_block(json.dumps(converted), name=name)
