"""`FixtureClient`, the one no-network client, and `make_client`."""

import asyncio
import json

import pytest
from helpers.litellm_capture import client as live_client
from helpers.litellm_capture import mock_reply, route
from pydantic import BaseModel

from onolys_engine.errors import ConfigError
from onolys_engine.llm import (
    FixtureClient,
    FixtureMiss,
    LiteLLMClient,
    LLMConfig,
    LLMRequest,
    LLMTimeout,
    Message,
    MetricsCollector,
    make_client,
)
from onolys_engine.llm.warm import warm_then_fanout

pytestmark = pytest.mark.unit


class Out(BaseModel):
    answer: str


def req(text="hello", **kw) -> LLMRequest:
    base = dict(messages=[Message("system", "sys"), Message("user", text)], response_model=Out)
    return LLMRequest(**{**base, **kw})


SCHEMA = {"type": "object", "properties": {"count": {"type": "integer"}}, "required": ["count"]}


async def test_replay_by_request_key_and_miss_names_the_key(tmp_path):
    c = FixtureClient(tmp_path)
    with pytest.raises(FixtureMiss, match=FixtureClient.key_for(req())):
        await c.send(req())
    (tmp_path / f"{FixtureClient.key_for(req())}.json").write_text('{"answer": "hit"}')
    res = await c.send(req())
    assert res.parsed == Out(answer="hit") and res.model == "fixture"
    with pytest.raises(FixtureMiss):
        await c.send(req("different"))


async def test_a_dynamic_schema_reply_is_a_plain_dict(tmp_path):
    r = LLMRequest(messages=[Message("user", "x")], response_schema=SCHEMA)
    (tmp_path / f"{FixtureClient.key_for(r)}.json").write_text('{"count": 3}')
    assert (await FixtureClient(tmp_path).send(r)).parsed == {"count": 3}


def test_key_covers_messages_cache_marks_and_schema_but_not_key_order():
    base = req()
    assert FixtureClient.key_for(base) == FixtureClient.key_for(req())
    assert FixtureClient.key_for(base) != FixtureClient.key_for(req("other"))
    marked = req(messages=[Message("system", "sys", cache=True), Message("user", "hello")])
    assert FixtureClient.key_for(base) != FixtureClient.key_for(marked)
    a = LLMRequest(messages=[Message("user", "x")], response_schema=SCHEMA)
    reordered = LLMRequest(messages=[Message("user", "x")], response_schema=dict(reversed(SCHEMA.items())))
    changed = LLMRequest(messages=[Message("user", "x")], response_schema={**SCHEMA, "required": []})
    assert FixtureClient.key_for(a) == FixtureClient.key_for(reordered)
    assert FixtureClient.key_for(a) != FixtureClient.key_for(changed)


async def test_replies_callable_answers_and_dicts_are_validated():
    c = FixtureClient(replies=lambda r: {"answer": r.messages[-1].content.upper()})
    assert (await c.send(req())).parsed == Out(answer="HELLO")
    model = FixtureClient(replies=lambda r: Out(answer="m"))
    assert (await model.send(req())).parsed == Out(answer="m")


async def test_replies_may_return_an_exception_to_raise():
    c = FixtureClient(replies=lambda r: LLMTimeout("slow"))
    with pytest.raises(LLMTimeout):
        await c.send(req())


async def test_error_is_raised_for_every_call_and_recorded_in_metrics():
    m = MetricsCollector()
    c = FixtureClient(error=LLMTimeout("x"))
    with pytest.raises(LLMTimeout):
        await c.send(req(), m)
    assert m.records[0]["ok"] is False


async def test_received_keeps_requests_in_start_order_and_metrics_are_recorded():
    m = MetricsCollector()
    c = FixtureClient(replies=lambda r: {"answer": "x"})
    a, b = req("a"), req("b")
    await c.send(a, m)
    await c.send(b, m)
    assert c.received == [a, b]
    assert m.snapshot()["calls"] == 2 and m.records[0]["model"] == "fixture"


async def test_events_show_warm_up_finishing_before_the_fan_out_starts():
    c = FixtureClient(replies=lambda r: {"answer": "x"})
    await warm_then_fanout(lambda: c.send(req("0")), [lambda i=i: c.send(req(str(i))) for i in (1, 2)])
    assert c.events[:2] == [("start", 0), ("end", 0)]
    assert {e for e in c.events[2:4]} == {("start", 1), ("start", 2)}


async def test_record_mode_stores_the_live_reply_and_replays_it(tmp_path):
    inner = live_client({"mid": route(mock_reply('{"answer": "live"}'))})
    r = req(model="mid")
    recorded = await FixtureClient(tmp_path, inner=inner).send(r)
    assert type(recorded.parsed) is Out and recorded.parsed.answer == "live"
    path = tmp_path / f"{FixtureClient.key_for(r)}.json"
    assert json.loads(path.read_text()) == {"answer": "live"}
    assert (await FixtureClient(tmp_path).send(r)).parsed == Out(answer="live")


async def test_record_mode_replays_existing_files_without_calling_the_live_client(tmp_path):
    r = req()
    (tmp_path / f"{FixtureClient.key_for(r)}.json").write_text('{"answer": "kept"}')
    inner = FixtureClient(error=AssertionError("live client must not be called"))
    assert (await FixtureClient(tmp_path, inner=inner).send(r)).parsed.answer == "kept"
    assert inner.received == []


async def test_concurrent_calls_interleave():
    c = FixtureClient(replies=lambda r: {"answer": "x"})
    await asyncio.gather(c.send(req("a")), c.send(req("b")))
    assert [e for e in c.events[:2]] == [("start", 0), ("start", 1)]


def test_make_client_modes(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_RECORD", raising=False)
    for mode in ("stub", "fixture"):
        assert isinstance(make_client(LLMConfig(llm_mode=mode, fixture_dir=str(tmp_path))), FixtureClient)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert isinstance(make_client(LLMConfig(llm_mode="live")), LiteLLMClient)


def test_make_client_live_records_under_llm_record(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("LLM_RECORD", "1")
    made = make_client(LLMConfig(llm_mode="live", fixture_dir=str(tmp_path)))
    assert isinstance(made, FixtureClient) and isinstance(made._inner, LiteLLMClient)


def test_make_client_live_checks_api_keys_but_replay_modes_do_not(monkeypatch, tmp_path):
    monkeypatch.delenv("MY_KEY", raising=False)
    routes = {"mid": route(api_key_env="MY_KEY")}
    with pytest.raises(ConfigError, match="MY_KEY"):
        make_client(LLMConfig(llm_mode="live", routes=routes))
    monkeypatch.setenv("MY_KEY", "x")
    assert isinstance(make_client(LLMConfig(llm_mode="live", routes=routes)), LiteLLMClient)
    monkeypatch.delenv("MY_KEY")
    make_client(LLMConfig(llm_mode="stub", routes=routes))
    make_client(LLMConfig(llm_mode="fixture", fixture_dir=str(tmp_path), routes=routes))


async def test_make_client_forwards_fixture_reply_callback():
    request = req("synthetic request")
    made = make_client(
        LLMConfig(llm_mode="stub"), replies=lambda received: {"answer": received.messages[-1].content}
    )
    assert isinstance(made, FixtureClient)
    assert (await made.send(request)).parsed == Out(answer="synthetic request")
    assert made.received == [request]
