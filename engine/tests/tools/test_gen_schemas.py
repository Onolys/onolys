"""The one-shot scoring schema is generated from the protocol and report contract."""

import json

from helpers.tools import load_tool

from onolys_engine import Engine


def test_generated_schema_matches_committed_subset():
    tool = load_tool("gen_schemas")
    schema = Engine.load("oneshot-single").output_schema()
    assert schema == tool.generate_schema()
    assert tool.OUTPUT.read_text() == json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    assert set(schema["properties"]) == {"counts", "globals", "tips"}
    assert len(schema["properties"]["counts"]["properties"]) == 10
    assert len(schema["properties"]["globals"]["properties"]) == 4
