"""Request validation, the metrics collector and the provider schema projection."""

import json
from copy import deepcopy

import pytest
from pydantic import BaseModel

from onolys_engine.implementation.llm import (
    LLMRequest,
    Message,
    MetricsCollector,
    Usage,
    to_provider_schema,
)

pytestmark = pytest.mark.unit

SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Output",
    "$defs": {"Count": {"type": "integer", "minimum": 0, "default": 0}},
    "type": "object",
    "properties": {"count": {"$ref": "#/$defs/Count"}},
    "required": ["count"],
    "additionalProperties": False,
}
PROVIDER_SCHEMA = {
    "type": "object",
    "properties": {"count": {"type": "integer"}},
    "required": ["count"],
    "additionalProperties": False,
}


class Out(BaseModel):
    count: int


def test_request_requires_exactly_one_schema_source():
    msgs = [Message("user", "x")]
    with pytest.raises(ValueError, match="exactly one"):
        LLMRequest(messages=msgs, response_model=Out, response_schema=SCHEMA)
    with pytest.raises(ValueError, match="exactly one"):
        LLMRequest(messages=msgs)
    assert LLMRequest(messages=msgs, response_schema=SCHEMA).response_model is None


def test_request_allows_at_most_two_cache_breakpoints():
    marked = [Message("system", s, cache=True) for s in "abc"]
    with pytest.raises(ValueError, match="cache breakpoints"):
        LLMRequest(messages=marked, response_model=Out)
    LLMRequest(messages=marked[:2], response_model=Out)


def test_metrics_snapshot_sums_by_route_and_never_holds_prompt_text():
    m = MetricsCollector()
    r = LLMRequest(messages=[Message("user", "SECRET")], model="cheap", response_model=Out, unit="1")
    m.record(r, "p/m", Usage(100, 10, cache_read_tokens=50), 12.34, 1, True)
    m.record(r, "p/m", Usage(100, 10), 5.0, 2, False, "timeout")
    snap = m.snapshot()
    assert snap["calls"] == 2 and snap["ok"] == 1
    assert snap["by_tier"]["cheap"]["input_tokens"] == 200
    assert snap["cache_hit_ratio"] == round(50 / 250, 4)
    assert snap["records"][1]["error_kind"] == "timeout"
    assert "SECRET" not in json.dumps(snap)


def test_provider_schema_inlines_refs_without_mutating_or_stripping_property_names():
    schema = deepcopy(SCHEMA)
    schema["properties"]["minimum"] = {"type": "string", "minLength": 1, "maxLength": 4}
    original = deepcopy(schema)
    expected = deepcopy(PROVIDER_SCHEMA)
    expected["properties"]["minimum"] = {"type": "string"}
    assert to_provider_schema(schema) == expected
    assert schema == original
    nested = {
        "type": "object",
        "additionalProperties": {"$ref": "#/$defs/Count"},
        "$defs": SCHEMA["$defs"],
    }
    assert to_provider_schema(nested) == {
        "type": "object",
        "additionalProperties": {"type": "integer"},
    }


def test_provider_schema_rejects_recursive_and_nonlocal_refs():
    for schema in (
        {"$ref": "https://example.com/schema"},
        {"$defs": {"Self": {"$ref": "#/$defs/Self"}}, "$ref": "#/$defs/Self"},
    ):
        with pytest.raises(ValueError, match="reference"):
            to_provider_schema(schema)
