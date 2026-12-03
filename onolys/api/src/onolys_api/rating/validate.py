"""Rating-card schema and validation built from the engine protocol at app startup.

Drafts check shape, limits and UTF-8 JSON size; final cards also need a non-empty goal.
Issues carry only paths and codes, never card text.
"""

import json
from functools import cache
from typing import Any

from jsonschema import Draft202012Validator
from onolys_engine import MAX_CHANGE_GOAL_CHARS
from pydantic import BaseModel

from onolys_api.pipeline.engine import miti_engine
from onolys_api.utils import log
from onolys_api.utils.constants import (
    MAX_CARD_BYTES,
    RATING_MAX_ISSUE_SEGMENT,
    RATING_MAX_NOTES,
    RATING_MAX_TEXT,
)


class Issue(BaseModel):
    """One `validate_rating` problem: a path into the card and a code, never any text."""

    path: str
    code: str


_BY_VALIDATOR = {
    "type": "invalid_type",
    "maxLength": "too_long",
    "minimum": "out_of_range",
    "maximum": "out_of_range",
    "required": "required",
}


def _seg(k: Any) -> str:
    """Bound one issue path component before exposing it to a caller."""
    return str(k)[:RATING_MAX_ISSUE_SEGMENT]


def _join(*parts: Any) -> str:
    """Build a slash-delimited location from bounded issue path components."""
    return "/".join(_seg(p) for p in parts)


def _schema_issues(obj: dict) -> list[Issue]:
    """Map schema failures to public locations and codes, listing each unknown key separately."""
    out: list[Issue] = []
    for e in Draft202012Validator(rating_schema()).iter_errors(obj):
        path = [*e.absolute_path]
        if e.validator == "additionalProperties":
            known = e.schema.get("properties", {})
            if isinstance(e.instance, dict):
                out += [Issue(path=_join(*path, k), code="unknown_key")
                        for k in e.instance if k not in known]
            continue
        out.append(Issue(path=_join(*path), code=_BY_VALIDATOR.get(e.validator, "invalid")))
    return out


def validate_rating(obj: Any, final: bool) -> list[Issue]:
    """Check shape and limits, then prepend a size issue; final cards also need a goal.

    A missing item stays null (never defaulted). Use `is_no_rating` for the "no rating" run test.
    """
    if not isinstance(obj, dict):
        issues = [Issue(path="", code="invalid_type")]
    else:
        issues = _schema_issues(obj)
        goal = obj.get("change_goal")
        if final and (not isinstance(goal, str) or not goal.strip()):
            issues.append(Issue(path="change_goal", code="required"))
    log.emit("rating_validated", final=final, issues=len(issues))
    if card_size(obj) > MAX_CARD_BYTES:
        issues.insert(0, Issue(path="", code="too_large"))
    return issues


def is_no_rating(obj: Any) -> bool:
    """True for a card with no score, no count and no non-blank notes (a "no rating" run)."""
    if not isinstance(obj, dict):
        return True
    for section, field in (("globals", "score"), ("counts", "count")):
        sec = obj.get(section)
        if isinstance(sec, dict) and any(
            isinstance(v, dict) and v.get(field) is not None for v in sec.values()
        ):
            return False
    notes = obj.get("notes")
    return not (isinstance(notes, str) and notes.strip())


def _nullable(kind: str | list[str], **limits: Any) -> dict[str, Any]:
    """Allow unfilled card fields while keeping their schema constraints."""
    kinds = [kind] if isinstance(kind, str) else kind
    return {"type": [*kinds, "null"], **limits}


def build_rating_schema(protocol: dict[str, Any]) -> dict[str, Any]:
    """The card schema for `protocol` (its `id`, `version` and `items`)."""
    example = {
        "type": ["object", "null"],
        "additionalProperties": False,
        "properties": {
            "at_s": _nullable(["integer", "number"], minimum=0),
            "text": _nullable("string", maxLength=RATING_MAX_TEXT),
        },
    }

    def entry(properties: dict[str, Any]) -> dict[str, Any]:
        return {"type": "object", "additionalProperties": False, "properties": properties}

    def section(kind: str, fields: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                i["id"]: entry(fields(i)) for i in protocol["items"] if i["kind"] == kind
            },
        }

    globals_ = section("global", lambda i: {
        "score": _nullable(
            "integer", minimum=i["scale"]["min"], maximum=i["scale"]["max"]
        ),
        "reason": _nullable("string", maxLength=RATING_MAX_TEXT),
        "example": example,
    })
    counts = section("count", lambda i: {
        "count": _nullable("integer", minimum=0),
        "note": _nullable("string", maxLength=RATING_MAX_TEXT),
    })
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://onolys.invalid/schemas/{protocol['id']}-{protocol['version']}/"
               "rating.schema.json",
        "title": f"{protocol['id'].upper()} {protocol['version']} rating card",
        "$comment": (
            "Partial ratings use protocol item IDs for globals and counts. "
            "The API requires a nonblank change_goal on final submission."
        ),
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "change_goal": _nullable("string", maxLength=MAX_CHANGE_GOAL_CHARS),
            "globals": globals_,
            "counts": counts,
            "notes": _nullable("string", maxLength=RATING_MAX_NOTES),
        },
    }


@cache
def rating_schema() -> dict[str, Any]:
    """The schema of the MITI protocol, built from `Engine.protocol()` on first use (the app
    calls it at startup)."""
    return build_rating_schema(miti_engine().protocol().data | {
        "id": miti_engine().protocol().id, "version": miti_engine().protocol().version,
    })


def card_size(obj: Any) -> int:
    """The stored card size in UTF-8 JSON bytes, including unknown keys."""
    return len(json.dumps(obj, ensure_ascii=False, default=str).encode())
