"""`LiteLLMClient` against LiteLLM's own mock (`mock_response` in the route's extra params)."""

import asyncio
import json
import time

import httpx
import litellm
import pytest
from helpers.litellm_capture import OK, client, mock_reply, route
from pydantic import BaseModel

from onolys_engine.implementation.llm import (
    LLMBadOutput,
    LLMCreditsExhausted,
    LLMRateLimited,
    LLMRequest,
    LLMTimeout,
    LLMUnavailable,
    Message,
    MetricsCollector,
    Usage,
)
from onolys_engine.implementation.llm.litellm_client import _cost
from onolys_engine.implementation.llm.prices import PriceBook, price_book
from onolys_engine.implementation.utils.constants import PRICES_ENV
from onolys_engine.implementation.utils.errors import ConfigError

from .fixtures import provider_errors as fx

pytestmark = pytest.mark.unit


def test_litellm_provides_async_decisions():
    from litellm import adecisions

    assert callable(adecisions)


class Out(BaseModel):
    answer: str


def req(**kw) -> LLMRequest:
    base = dict(
        messages=[Message("system", "sys"), Message("user", "hello")],
        model="mid",
        response_model=Out,
        unit="u",
    )
    return LLMRequest(**{**base, **kw})


def one(r):
    return {"mid": r}


# --- reply, usage, accounting -------------------------------------------------------------


def test_invalid_configured_prices_reject_client_before_provider_call(
    tmp_path, monkeypatch, request,
):
    path = tmp_path / "prices.yaml"
    path.write_text("models: {model: {unexpected: 1}}", encoding="utf-8")
    monkeypatch.setenv(PRICES_ENV, str(path))
    price_book.cache_clear()
    request.addfinalizer(price_book.cache_clear)

    with pytest.raises(ConfigError, match="unexpected"):
        client()


async def test_reply_is_parsed_and_usage_comes_from_the_provider_response():
    m = MetricsCollector()
    c = client(one(route(mock_reply(OK, cache_read_input_tokens=3, cache_creation_input_tokens=2))))
    res = await c.send(req(), m)
    assert res.parsed == Out(answer="ok") and res.attempts == 1 and res.latency_ms >= 0
    u = res.usage
    assert (u.input_tokens, u.output_tokens) == (10, 4)
    assert (u.cache_read_tokens, u.cache_write_tokens) == (3, 2)
    snap = m.snapshot()
    assert snap["calls"] == 1 and snap["by_tier"]["mid"]["input_tokens"] == 10
    assert "hello" not in json.dumps(snap)


@pytest.mark.parametrize(("env", "enabled", "capture"), [
    ("staging", "true", True),
    ("staging", "", False),
    ("prod", "true", False),
    ("local", "true", False),
])
async def test_failed_chat_response_capture(monkeypatch, caplog, env, enabled, capture):
    monkeypatch.setenv("ENV", env)
    monkeypatch.setenv("LOG_FAILED_MODEL_OUTPUTS", enabled)
    response = '{"answer": null, "diagnostic": "provider reply"}'
    c = client(one(route(response)))
    with pytest.raises(LLMBadOutput):
        await c.send(req(retry_bad_output=False))
    records = [r for r in caplog.records if r.getMessage() == "model_output_failed"]
    if capture:
        (record,) = records
        assert record.failed_model_output == response
        assert record.fields["unit"] == "u"
        assert record.fields["attempt"] == 1
        assert record.fields["reason"] == "schema_validation"
        assert "hello" not in str(record.__dict__)
    else:
        assert records == []


async def test_post_parse_failure_keeps_full_reply_in_ordered_parts(monkeypatch, caplog):
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LOG_FAILED_MODEL_OUTPUTS", "true")
    monkeypatch.setenv("TEST_REPLY_KEY", "provider-test-secret")
    response = json.dumps({"answer": "🌱" * 25_000 + "provider-test-secret"}, ensure_ascii=False)
    c = client(one(route(mock_reply(response), api_key_env="TEST_REPLY_KEY")))
    parsed = await c.send(req())
    assert not [r for r in caplog.records if r.getMessage() == "model_output_failed"]

    parsed.reject("part_coverage")

    records = [r for r in caplog.records if r.getMessage() == "model_output_failed"]
    assert [r.fields["output_part"] for r in records] == [1, 2, 3]
    assert {r.fields["output_parts"] for r in records} == {3}
    assert len({r.fields["diagnostic_id"] for r in records}) == 1
    assert "".join(r.failed_model_output for r in records) == response.replace(
        "provider-test-secret", "<redacted>",
    )


async def test_cost_is_priced_by_litellm_and_unknown_when_unpriced():
    priced = await client(one(route(litellm_id="openai/gpt-4o"))).send(req())
    assert priced.usage.cost_usd and priced.usage.cost_usd > 0
    assert (await client(one(route())).send(req())).usage.cost_usd is None


def test_unmapped_provider_price_falls_back_to_the_shared_price_book(monkeypatch):
    model = "openai/unpriced-test-model"
    price_book = PriceBook({model: {
        "input_usd_per_million": 1.0, "output_usd_per_million": 2.0,
    }})
    monkeypatch.setattr("onolys_engine.implementation.llm.prices.price_book", lambda: price_book)
    response = litellm.ModelResponse(**mock_reply(), model=model)
    assert _cost(response, model, Usage(input_tokens=10, output_tokens=4)) == pytest.approx(0.000018)


def test_unexpected_pricing_failure_propagates(monkeypatch):
    def broken_price(**kwargs):
        raise ValueError("invalid accounting state")

    monkeypatch.setattr(litellm, "completion_cost", broken_price)
    with pytest.raises(ValueError, match="invalid accounting state"):
        _cost(object(), "openai/gpt-4o", Usage())


async def test_fenced_json_reply_is_accepted():
    res = await client(one(route(mock_reply('```json\n{"answer": "ok"}\n```')))).send(req())
    assert res.parsed == Out(answer="ok") and res.attempts == 1


async def test_dynamic_schema_reply_is_a_plain_dict():
    schema = {"type": "object", "properties": {"count": {"type": "integer"}}}
    res = await client(one(route(mock_reply('{"count": 2}')))).send(
        LLMRequest(messages=[Message("user", "x")], model="mid", response_schema=schema)
    )
    assert type(res.parsed) is dict and res.parsed == {"count": 2}


# --- the request LiteLLM is given ---------------------------------------------------------


async def test_route_fields_become_litellm_arguments(call_log):
    r = route(
        litellm_id="openai/gpt-4o",
        max_retries=3,
        extra_params={"reasoning_effort": "low"},
        supports_temperature=True,
    )
    await client(one(r)).send(req(temperature=0.3))
    await call_log.settle(1)
    sent = call_log.calls[0]
    assert sent["model"] == "gpt-4o"
    assert sent["response_format"] == {"type": "json_object"}
    assert sent["max_tokens"] == 500 and sent["litellm_params"]["timeout"] == 30
    assert sent["litellm_params"]["drop_params"] is True
    assert sent["max_retries"] == 3  # num_retries = route.max_retries
    assert sent["optional_params"]["reasoning_effort"] == "low"
    assert sent["optional_params"]["temperature"] == 0.3


async def test_temperature_is_left_out_when_the_route_does_not_support_it(call_log):
    await client(one(route(supports_temperature=False))).send(req(temperature=0.3))
    await call_log.settle(1)
    assert "temperature" not in call_log.calls[0]["optional_params"]


async def test_structured_output_mode_selects_response_format(call_log):
    await client(one(route(structured_output_mode="json_schema"))).send(req())
    await call_log.settle(1)
    rf = call_log.calls[0]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["name"] == "Out"
    assert rf["json_schema"]["schema"]["properties"]["answer"]["type"] == "string"


async def test_max_tokens_and_timeout_default_to_the_route_and_are_clamped_to_it(call_log):
    c = client(one(route()))
    await c.send(req())  # absent: the route's values
    await c.send(req(max_tokens=10_000, timeout_s=999))  # larger: clamped
    await c.send(req(max_tokens=7, timeout_s=2))  # smaller: kept
    await call_log.settle(3)
    got = {(k["max_tokens"], k["litellm_params"]["timeout"]) for k in call_log.calls}
    assert got == {(500, 30), (7, 2)}
    assert len(call_log.calls) == 3


async def test_system_messages_become_cache_marked_blocks_for_anthropic_ephemeral(call_log):
    r = route(caching_mode="anthropic_ephemeral")
    messages = [
        Message("system", "ONE", cache=True),
        Message("system", "TWO", cache=True),
        Message("system", "sys"),
        Message("user", "hello"),
    ]
    await client(one(r)).send(req(messages=messages))
    await call_log.settle(1)
    system, user = call_log.calls[0]["messages"]
    assert [b["text"] for b in system["content"]] == ["ONE", "TWO", "sys"]
    assert [("cache_control" in b) for b in system["content"]] == [True, True, False]
    assert user == {"role": "user", "content": "hello"}


@pytest.mark.parametrize("mode", ["none", "provider_implicit"])
async def test_system_messages_are_joined_text_without_cache_marks_otherwise(mode, call_log):
    messages = [Message("system", "ONE", cache=True), Message("system", "sys"), Message("user", "q")]
    await client(one(route(caching_mode=mode))).send(req(messages=messages))
    await call_log.settle(1)
    sent = call_log.calls[0]["messages"]
    assert sent[0] == {"role": "system", "content": "ONE\n\nsys"}
    assert "cache_control" not in json.dumps(sent)


async def test_anthropic_route_without_cache_marks_sends_plain_text(call_log):
    await client(one(route(caching_mode="anthropic_ephemeral"))).send(req())
    await call_log.settle(1)
    assert call_log.calls[0]["messages"][0] == {"role": "system", "content": "sys"}


async def test_unknown_route_is_a_config_error():
    with pytest.raises(ConfigError, match="nope"):
        await client(one(route())).send(req(model="nope"))


@pytest.mark.parametrize(
    ("litellm_id", "effort"),
    [
        ("openai/gpt-6.1-terra", "none"),
        ("openai/gpt-6.1-sol", "xhigh"),
        ("anthropic/claude-sonnet-5-5", "low"),
        ("gemini/gemini-4-neon", "low"),
    ],
)
async def test_reasoning_effort_reaches_the_provider_call(litellm_id, effort, call_log):
    r = route(litellm_id=litellm_id, supports_temperature=False, extra_params={"reasoning_effort": effort})
    await client(one(r)).send(req(max_tokens=300))
    await call_log.settle(1)
    sent = call_log.calls[0]
    assert sent["optional_params"]["reasoning_effort"] == effort
    assert sent["max_tokens"] == 300 and "temperature" not in sent["optional_params"]


# --- output-schema retry and truncation ---------------------------------------------------


@pytest.mark.parametrize("bad", ["not json", '{"wrong": 1}', "[]"])
async def test_invalid_output_is_asked_for_again_up_to_route_max_retries(bad, call_log):
    m = MetricsCollector()
    # The output-schema retry is immediate: a long route backoff must not delay it.
    started = time.monotonic()
    with pytest.raises(LLMBadOutput):
        await client(one(route(mock_reply(bad), max_retries=3, backoff_s=60))).send(req(), m)
    assert time.monotonic() - started < 10
    await call_log.settle(4)
    assert len(call_log.calls) == 4  # 1 + route.max_retries
    rec = m.records[0]
    assert rec["ok"] is False and rec["attempts"] == 4 and rec["error_kind"] == "bad_output"
    # every received response is billed, even those that failed validation
    assert (rec["input_tokens"], rec["output_tokens"]) == (40, 16)


async def test_invalid_output_with_no_route_retries_is_one_attempt(call_log):
    with pytest.raises(LLMBadOutput):
        await client(one(route(mock_reply("not json"), max_retries=0))).send(req())
    await call_log.settle(1)
    assert len(call_log.calls) == 1


async def test_unusable_reply_never_leaks_into_the_error_or_metrics():
    m = MetricsCollector()
    with pytest.raises(LLMBadOutput) as exc:
        await client(one(route(mock_reply("PRIVATE malformed")))).send(req(), m)
    assert "PRIVATE" not in str(exc.value) + json.dumps(m.records)


async def test_truncated_reply_is_not_retried_and_logs_partial_reply(call_log, monkeypatch, caplog):
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LOG_FAILED_MODEL_OUTPUTS", "true")
    monkeypatch.setenv("TEST_REPLY_TOKEN", "credential-value")
    m = MetricsCollector()
    body = '{"answer": "cut", "key": "keep this", "access_token": "credential-value", "last'
    r = route(mock_reply(body, finish_reason="length"))
    with pytest.raises(LLMBadOutput, match="token limit") as exc:
        await client(one(r)).send(req(), m)
    await call_log.settle(1)
    assert len(call_log.calls) == 1 and exc.value.no_retry is True
    assert m.records[0]["attempts"] == 1 and m.records[0]["output_tokens"] == 4
    (record,) = [r for r in caplog.records if r.getMessage() == "model_output_failed"]
    assert record.fields["reason"] == "token_limit"
    assert record.fields["finish_reason"] == "length"
    assert record.failed_model_output == body.replace("credential-value", "<redacted>")


# --- deadline awareness -------------------------------------------------------------------

LONG = dict(timeout_s=600, max_retries=2)


async def test_attempt_timeout_is_clamped_to_the_time_left_before_the_deadline(call_log):
    await client(one(route(**LONG))).send(req(deadline=time.monotonic() + 480))
    await call_log.settle(1)
    assert 400 < call_log.calls[0]["litellm_params"]["timeout"] <= 480


async def test_no_deadline_uses_the_full_route_timeout(call_log):
    await client(one(route(**LONG))).send(req())
    await call_log.settle(1)
    assert call_log.calls[0]["litellm_params"]["timeout"] == 600


async def test_retry_is_allowed_when_a_minimum_attempt_window_is_left(call_log):
    r = route(mock_reply("bad"), **LONG)
    metrics = MetricsCollector()
    with pytest.raises(LLMBadOutput):
        await client(one(r)).send(req(deadline=time.monotonic() + 100), metrics)
    await call_log.settle(3)
    assert len(call_log.calls) == 3  # initial attempt plus the route's two retries
    assert metrics.records[0]["attempts"] == 3
    assert all(k["litellm_params"]["timeout"] <= 100 for k in call_log.calls)
    assert all(k["max_retries"] == 2 for k in call_log.calls)


async def test_no_retry_when_less_than_the_attempt_window_is_left(call_log):
    r = route(mock_reply("bad"), **LONG)
    with pytest.raises(LLMBadOutput):
        await client(one(r)).send(req(deadline=time.monotonic() + 30))
    await call_log.settle(1)
    await asyncio.sleep(0.1)
    assert len(call_log.calls) == 1 and call_log.calls[0]["litellm_params"]["timeout"] <= 30
    assert call_log.calls[0]["max_retries"] == 0  # no transport retries either


# --- errors -------------------------------------------------------------------------------


def status_error(status: int, headers: dict | None = None):
    response = httpx.Response(status, headers=headers, request=httpx.Request("POST", "https://x"))
    return response


async def test_rate_limit_maps_to_rate_limited_with_the_retry_after_hint():
    exc = litellm.RateLimitError(
        "slow down", "openai", "m", response=status_error(429, {"retry-after": "7"})
    )
    m = MetricsCollector()
    with pytest.raises(LLMRateLimited) as err:
        await client(one(route(exc))).send(req(), m)
    assert err.value.retry_after == 7 and err.value.http_status == 429
    assert not issubclass(LLMRateLimited, LLMUnavailable)
    assert m.records[0]["error_kind"] == "rate_limited"


async def test_auth_error_maps_to_unavailable_with_provider_fields():
    exc = litellm.AuthenticationError("bad key", "openai", "m")
    with pytest.raises(LLMUnavailable) as err:
        await client(one(route(exc))).send(req())
    assert err.value.provider == "openai" and err.value.http_status == 401
    assert err.value.error_type == "AuthenticationError"


async def test_provider_error_text_is_redacted_of_prompts_and_keys(monkeypatch):
    monkeypatch.setenv("MY_KEY", "sk-very-secret-value")
    leak = "PRIVATE patient words"
    exc = litellm.BadRequestError(
        f"rejected {leak}; Authorization: Bearer sk-abc123; api_key=sk-very-secret-value",
        "openai",
        "m",
    )
    r = route(exc, api_key_env="MY_KEY")
    with pytest.raises(LLMUnavailable) as err:
        await client(one(r)).send(req(messages=[Message("user", leak)]))
    text = err.value.provider_error
    assert "rejected" in text
    for secret in (leak, "sk-abc123", "sk-very-secret-value"):
        assert secret not in text


async def test_timeout_maps_to_llm_timeout():
    m = MetricsCollector()
    with pytest.raises(LLMTimeout):
        await client(one(route(extra_params={"mock_delay": 5}, timeout_s=0.05))).send(req(), m)
    assert m.records[0]["ok"] is False and m.records[0]["error_kind"] == "timeout"


async def test_cancellation_is_not_swallowed_and_is_recorded():
    m = MetricsCollector()
    task = asyncio.create_task(client(one(route(extra_params={"mock_delay": 5}))).send(req(), m))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert m.records[0]["error_kind"] == "cancelled"


# --- transport retries are LiteLLM's own --------------------------------------------------


async def test_litellm_retries_a_rate_limit_with_num_retries_from_the_route():
    """The client adds no retry loop: `num_retries=route.max_retries` makes LiteLLM itself
    retry a 429 (its backoff waits between attempts), where max_retries=0 fails at once.

    LiteLLM's mock raises before any HTTP call, so provider `Retry-After` handling (done by
    the provider SDK, or its router) cannot be observed here; its own retry waits 1 s first."""
    exc = litellm.RateLimitError(
        "slow down", "openai", "m", response=status_error(429, {"retry-after": "30"})
    )

    async def elapsed(max_retries: int) -> float:
        started = time.monotonic()
        with pytest.raises(LLMRateLimited):
            await client(one(route(exc, max_retries=max_retries))).send(req())
        return time.monotonic() - started

    assert await elapsed(0) < 0.9
    assert await elapsed(2) >= 1.0


# --- concurrency --------------------------------------------------------------------------


async def test_route_max_concurrency_limits_parallel_calls(call_log):
    r = route(max_concurrency=2, extra_params={"mock_delay": 0.1})
    c = client(one(r))
    await asyncio.gather(*(c.send(req()) for _ in range(6)))
    await call_log.settle(6)
    assert call_log.peak_overlap() == 2


async def test_semaphores_are_per_route_and_a_slow_route_does_not_block_another():
    routes = {
        "ra": route(max_concurrency=1, extra_params={"mock_delay": 0.6}),
        "rb": route(max_concurrency=1),
    }
    c = client(routes)
    blocked = asyncio.create_task(c.send(req(model="ra")))
    await asyncio.sleep(0.05)
    started = time.monotonic()
    res = await c.send(req(model="rb"))
    assert res.parsed.answer == "ok" and time.monotonic() - started < 0.4
    await blocked


@pytest.mark.parametrize("mock", [mock_reply('{"wrong": 1}'),
                                  mock_reply('{"answer": "ok"}', finish_reason="length")])
async def test_request_can_disable_only_response_parse_retries(call_log, mock):
    metrics = MetricsCollector()
    c = client(one(route(mock, max_retries=2, backoff_s=0)))
    request = req(retry_bad_output=False)
    with pytest.raises(LLMBadOutput):
        await c.send(request, metrics)
    await call_log.settle(1)
    assert len(call_log.calls) == 1
    assert call_log.calls[0]["max_retries"] == 2
    assert metrics.records[0]["attempts"] == 1
    assert metrics.records[0]["input_tokens"] == 10


# --- credits exhausted ---------------------------------------------------------------------


@pytest.mark.parametrize("make", [fx.openai_insufficient_quota, fx.anthropic_credit_balance_low])
async def test_credits_exhausted_is_classified_from_the_final_exception(make):
    with pytest.raises(LLMCreditsExhausted):
        await client(one(route(make(), max_retries=3, backoff_s=5))).send(req())
