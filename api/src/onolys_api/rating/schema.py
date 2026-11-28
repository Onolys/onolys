"""The rating-card JSON schema, built once from the engine's protocol: one id per item, the
global scale limits from the protocol, and the card limits the web form shares."""

from functools import cache
from typing import Any

from onolys_api.pipeline.engine import miti_engine

MAX_TEXT = 1000  # reason / note / example text
MAX_NOTES = 3000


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
            "text": _nullable("string", maxLength=MAX_TEXT),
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
        "reason": _nullable("string", maxLength=MAX_TEXT),
        "example": example,
    })
    counts = section("count", lambda i: {
        "count": _nullable("integer", minimum=0),
        "note": _nullable("string", maxLength=MAX_TEXT),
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
            "notes": _nullable("string", maxLength=MAX_NOTES),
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
