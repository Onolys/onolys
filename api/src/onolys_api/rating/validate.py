"""Rating-card schema and validation built from the engine protocol at app startup.

Drafts check shape, limits and UTF-8 JSON size; final cards also need a non-empty goal.
Issues carry only paths and codes, never card text.
"""

import json
from functools import cache
from typing import Any

from jsonschema import Draft202012Validator
from onolys_engine import log_event
from pydantic import BaseModel

from onolys_api.constants import (
    MAX_CARD_BYTES,
    RATING_MAX_ISSUE_SEGMENT,
    RATING_MAX_NOTES,
    RATING_MAX_TEXT,
)
from onolys_api.pipeline.engine import miti_engine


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


def _num(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def _int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _seg(k: Any) -> str:
    return str(k)[:RATING_MAX_ISSUE_SEGMENT]


def _join(*parts: Any) -> str:
    return "/".join(_seg(p) for p in parts)


def _schema_issues(obj: dict) -> list[Issue]:
    out: list[Issue] = []
    for e in Draft202012Validator(rating_schema()).iter_errors(obj):
        path = [*e.absolute_path]
        if path == ["change_goal"] and e.instance is None:
            continue  # an unset goal is incomplete, not malformed: only final requires it
        if e.validator == "additionalProperties":
            known = e.schema.get("properties", {})
            if isinstance(e.instance, dict):
                out += [Issue(path=_join(*path, k), code="unknown_key")
                        for k in e.instance if k not in known]
            continue
        out.append(Issue(path=_join(*path), code=_BY_VALIDATOR.get(e.validator, "invalid")))
    return out


def _pack_issues(obj: dict) -> list[Issue]:
    out: list[Issue] = []
    by_kind = {"global": {}, "count": {}}
    for it in protocol_items():
        by_kind.get(it["kind"], {})[it["id"]] = it
    for section, kind, field in (("globals", "global", "score"), ("counts", "count", "count")):
        sec = obj.get(section)
        if not isinstance(sec, dict):
            continue
        for k, v in sec.items():
            if k not in by_kind[kind]:
                out.append(Issue(path=_join(section, k), code="unknown_key"))
                continue
            val = v.get(field) if isinstance(v, dict) else None
            if kind == "global" and _int(val):
                scale = by_kind[kind][k].get("scale") or {}
                lo, hi = scale.get("min", val), scale.get("max", val)
                if not lo <= val <= hi:
                    out.append(Issue(path=_join(section, k, field), code="out_of_range"))
            if kind == "count" and _int(val) and val < 0:
                out.append(Issue(path=_join(section, k, field), code="out_of_range"))
            if isinstance(v, dict):
                nf = "note" if kind == "count" else "reason"
                note = v.get(nf)
                if isinstance(note, str) and len(note) > RATING_MAX_TEXT:
                    out.append(Issue(path=_join(section, k, nf), code="too_long"))
                ex = v.get("example")
                if isinstance(ex, dict) and isinstance(ex.get("text"), str) \
                        and len(ex["text"]) > RATING_MAX_TEXT:
                    out.append(Issue(path=_join(section, k, "example", "text"), code="too_long"))
    notes = obj.get("notes")
    if isinstance(notes, str) and len(notes) > RATING_MAX_NOTES:
        out.append(Issue(path="notes", code="too_long"))
    span = obj.get("coded_span")
    if isinstance(span, dict):
        a, b = span.get("from_s"), span.get("to_s")
        for name, v in (("from_s", a), ("to_s", b)):
            if _num(v) and v < 0:
                out.append(Issue(path=_join("coded_span", name), code="out_of_range"))
        if _num(a) and _num(b) and a >= 0 and b >= 0 and a > b:
            out.append(Issue(path="coded_span", code="order"))
    return out


def validate_rating(obj: Any, final: bool) -> list[Issue]:
    """Check shape and limits, then prepend a size issue; final cards also need a goal.

    A missing item stays null (never defaulted). Use `is_no_rating` for the "no rating" run test.
    """
    if not isinstance(obj, dict):
        issues = [Issue(path="", code="invalid_type")]
    else:
        issues = _schema_issues(obj) + _pack_issues(obj)
        goal = obj.get("change_goal")
        if final and (not isinstance(goal, str) or not goal.strip()):
            issues.append(Issue(path="change_goal", code="required"))
    seen: set[tuple[str, str]] = set()
    unique = []
    for i in issues:
        if (i.path, i.code) not in seen:
            seen.add((i.path, i.code))
            unique.append(i)
    log_event("rating_validated", final=final, issues=len(unique))
    if card_size(obj) > MAX_CARD_BYTES:
        unique.insert(0, Issue(path="", code="too_large"))
    return unique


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
        "title": f"{protocol['id'].upper()} {protocol['version']} rating card "
                 "(in-app rating input; keys must equal pack item ids)",
        "$comment": (
            "Stable contract shared by the report, API and web layers. Every item key "
            "optional/nullable (partial ratings are valid); change_goal is required to start a "
            "run by the API gate, not by this schema. coded_span.from_s/to_s are seconds."
        ),
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "change_goal": {"type": "string"},
            "coded_span": {
                "type": ["object", "null"],
                "additionalProperties": False,
                "properties": {
                    "from_s": {"type": "number", "minimum": 0},
                    "to_s": {"type": "number", "minimum": 0},
                },
            },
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


def protocol_items() -> list[dict[str, Any]]:
    return miti_engine().protocol().data["items"]


def card_size(obj: Any) -> int:
    """The stored card size in UTF-8 JSON bytes, including unknown keys."""
    return len(json.dumps(obj, ensure_ascii=False, default=str).encode())


def has_content(card: dict[str, Any]) -> bool:
    """True when any score, count or non-blank notes make this a rating."""
    return not is_no_rating(card)
