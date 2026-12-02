"""`send_json` and `send_cached` build the request a client receives."""

import pytest
from pydantic import BaseModel

from onolys_engine.implementation.llm import FixtureClient, Message, send_cached, send_json

pytestmark = pytest.mark.unit


class Out(BaseModel):
    answer: str


async def test_send_json_with_a_model_class_defaults_to_the_mid_route():
    c = FixtureClient(replies=lambda r: {"answer": "x"})
    res = await send_json(c, [Message("user", "q")], Out, max_tokens=50, unit="3", deadline=9.0)
    assert res.parsed == Out(answer="x")
    sent = c.received[0]
    assert sent.model == "mid" and sent.response_model is Out and sent.response_schema is None
    assert (sent.max_tokens, sent.unit, sent.deadline) == (50, "3", 9.0)


async def test_send_json_with_a_json_schema_dict():
    c = FixtureClient(replies=lambda r: {"count": 1})
    schema = {"type": "object"}
    res = await send_json(c, [Message("user", "q")], schema, model="strong")
    assert res.parsed == {"count": 1}
    sent = c.received[0]
    assert sent.response_schema == schema and sent.response_model is None and sent.model == "strong"


async def test_send_cached_puts_each_prefix_first_as_a_cache_marked_system_message():
    c = FixtureClient(replies=lambda r: {"answer": "x"})
    await send_cached(c, ["P1", "P2"], [Message("system", "rest"), Message("user", "q")], Out)
    assert c.received[0].messages == [
        Message("system", "P1", cache=True),
        Message("system", "P2", cache=True),
        Message("system", "rest"),
        Message("user", "q"),
    ]


async def test_more_than_two_cache_breakpoints_are_rejected():
    c = FixtureClient(replies=lambda r: {"answer": "x"})
    with pytest.raises(ValueError, match="cache breakpoints"):
        await send_cached(c, ["a", "b", "c"], [Message("user", "q")], Out)
