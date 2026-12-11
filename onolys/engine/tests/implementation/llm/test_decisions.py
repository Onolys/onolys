"""Exercise the decision seam and LiteLLM's TypeSafe adapter without a network."""

import asyncio
import json
import time
import traceback

import httpx
import pytest
from litellm.exceptions import ModelNotMappedError
from litellm.llms.custom_httpx.http_handler import AsyncHTTPHandler
from litellm.types.decisions import DecisionsResponse

from onolys_engine.implementation.llm import (
    DecisionAnswer,
    DecisionQuestion,
    DecisionRequest,
    FixtureClient,
    LiteLLMClient,
    LLMBadOutput,
    LLMConfig,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
    MetricsCollector,
)
from onolys_engine.implementation.llm.routes import Route

pytestmark = pytest.mark.unit


def request(**kwargs):
    return DecisionRequest(
        input="Clinician: hello",
        questions=[DecisionQuestion("code", "Pick a code", [("Q", "Question"), ("none", "No code")])],
        model="classifier",
        unit="jev-part",
        **kwargs,
    )


def client(**kwargs):
    route = Route(
        "typesafe/jev-1.14.0", api_key_env="TEST_DECISION_KEY", timeout_s=20, **kwargs
    )
    return LiteLLMClient(LLMConfig(routes={"classifier": route}))


def provider_reply(choice="Q", probabilities=None):
    return {
        "model": "jev-1.14.0",
        "answers": {
            "code": {
                "type": "choice",
                "choice": choice,
                "confidence": 0.75,
                "probabilities": {"Q": 0.75, "none": 0.25} if probabilities is None else probabilities,
            }
        },
        "usage": {"input_tokens": 83, "output_tokens": 1},
    }


def stub_transport(monkeypatch, response):
    calls = []
    monkeypatch.setenv("TEST_DECISION_KEY", "route-key-for-test")

    async def post(self, url, **kwargs):
        calls.append((url, kwargs))
        reply = response(len(calls))
        status, body, headers = reply if isinstance(reply, tuple) else (200, reply, {})
        return httpx.Response(
            status, json=body, headers=headers, request=httpx.Request("POST", url)
        ).raise_for_status()

    monkeypatch.setattr(AsyncHTTPHandler, "post", post)
    return calls


async def test_decision_uses_typesafe_transport_and_records_usage(monkeypatch):
    response = provider_reply()
    response["usage"].update(cached_tokens=4, cache_write_tokens=5)
    calls = stub_transport(monkeypatch, lambda _: response)
    metrics = MetricsCollector()

    result = await client(max_retries=3).decide(request(), metrics)

    assert result.answers == {"code": DecisionAnswer("Q", {"Q": 0.75, "none": 0.25})}
    assert result.model == "typesafe/jev-1.14.0"
    assert result.attempts == 1
    assert (result.usage.input_tokens, result.usage.output_tokens) == (83, 1)
    assert (result.usage.cache_read_tokens, result.usage.cache_write_tokens) == (4, 5)
    assert result.usage.cost_usd > 0
    assert len(metrics.records) == 1
    assert metrics.records[0]["unit"] == "jev-part"
    assert metrics.records[0]["input_tokens"] == 83

    url, call = calls[0]
    assert url.startswith("https://api.typesafe.ai/")
    assert call["headers"]["Authorization"] == "Bearer route-key-for-test"
    assert call["timeout"] == 20
    assert call["json"]["state"] == "Clinician: hello"
    assert call["json"]["questions"]["code"] == {
        "type": "choice",
        "instructions": "Pick a code",
        "criteria": {"Q": "Question", "none": "No code"},
    }


@pytest.mark.parametrize(
    "response",
    [
        {**provider_reply(), "answers": {}},
        provider_reply(choice="foreign"),
        provider_reply(probabilities={}),
        provider_reply(probabilities={"foreign": 1.0}),
        provider_reply(probabilities={"Q": 0.6, "none": 0.2, "foreign": 0.2}),
    ],
    ids=[
        "missing-answer", "unknown-choice", "empty-probabilities", "unknown-probability-label",
        "unknown-with-known-probability-labels",
    ],
)
async def test_invalid_decision_retries_once_then_raises(monkeypatch, response):
    calls = stub_transport(monkeypatch, lambda _: response)
    metrics = MetricsCollector()

    with pytest.raises(LLMBadOutput):
        await client(max_retries=3).decide(request(), metrics)

    assert len(calls) == 2
    assert len(metrics.records) == 1
    assert metrics.records[0]["error_kind"] == "bad_output"
    assert metrics.records[0]["attempts"] == 2
    assert metrics.records[0]["input_tokens"] == 166


@pytest.mark.parametrize("null", [False, True], ids=["missing", "null"])
async def test_decision_retries_sdk_validation_failure_once(monkeypatch, null):
    response = provider_reply()
    if null:
        response["answers"]["code"]["probabilities"] = None
    else:
        del response["answers"]["code"]["probabilities"]
    calls = stub_transport(monkeypatch, lambda _: response)
    metrics = MetricsCollector()

    with pytest.raises(LLMBadOutput) as raised:
        await client(max_retries=3, backoff_s=0).decide(request(), metrics)

    assert len(calls) == 2
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert len(metrics.records) == 1
    assert metrics.records[0]["error_kind"] == "bad_output"


async def test_invalid_classifier_reply_logs_each_validation_attempt(monkeypatch, caplog):
    monkeypatch.setenv("ENV", "staging")
    monkeypatch.setenv("LOG_FAILED_MODEL_OUTPUTS", "true")
    stub_transport(monkeypatch, lambda _: provider_reply(choice="foreign"))
    with pytest.raises(LLMBadOutput):
        await client().decide(request())
    logs = [r for r in caplog.records if r.getMessage() == "model_output_failed"]
    assert [r.fields["attempt"] for r in logs] == [1, 2]
    assert {r.fields["reason"] for r in logs} == {"Decision output used an unknown choice"}
    assert {r.fields["stage"] for r in logs} == {"jev-part"}
    assert json.loads(logs[0].failed_model_output)["answers"]["code"]["choice"] == "foreign"
    assert "Clinician: hello" not in logs[0].failed_model_output


async def test_decision_retries_transient_transport_and_bad_output_separately(monkeypatch):
    replies = iter([
        (429, {"error": "slow down"}, {"Retry-After": "0"}),
        (503, {"error": "unavailable"}, {}),
        provider_reply(choice="foreign"),
        provider_reply(),
    ])
    calls = stub_transport(monkeypatch, lambda _: next(replies))
    metrics = MetricsCollector()

    result = await client(max_retries=2, backoff_s=0).decide(request(), metrics)

    assert len(calls) == 4
    assert result.attempts == 2
    assert result.usage.input_tokens == 166
    assert len(metrics.records) == 1
    assert metrics.records[0]["ok"] is True


async def test_decision_caps_transient_transport_retries(monkeypatch):
    calls = stub_transport(monkeypatch, lambda _: (503, {"error": "unavailable"}, {}))

    with pytest.raises(LLMUnavailable):
        await client(max_retries=2, backoff_s=0).decide(request())

    assert len(calls) == 3


async def test_decision_provider_diagnostics_exclude_response_text(monkeypatch, caplog):
    sensitive = "hello and upstream-only credential"
    calls = stub_transport(monkeypatch, lambda _: (400, {"error": sensitive}, {}))
    metrics = MetricsCollector()

    with pytest.raises(LLMUnavailable) as raised:
        await client(max_retries=3, backoff_s=0).decide(request(), metrics)

    err = raised.value
    assert len(calls) == 1
    assert len(metrics.records) == 1
    assert (err.provider, err.model, err.http_status) == ("typesafe", "jev-1.14.0", 400)
    assert err.error_type
    assert err.provider_error is None
    assert err.__cause__ is None
    assert err.__context__ is None
    fields = [record.fields for record in caplog.records if record.getMessage() == "llm_provider_error"]
    assert fields == [{
        "provider": "typesafe",
        "model": "jev-1.14.0",
        "http_status": 400,
        "error_type": err.error_type,
    }]
    trace = "".join(traceback.format_exception(err))
    assert "hello" not in trace
    assert "upstream-only credential" not in trace


async def test_decision_skips_retry_after_when_deadline_leaves_no_room(monkeypatch):
    calls = stub_transport(
        monkeypatch, lambda _: (429, {"error": "slow down"}, {"Retry-After": "30"})
    )

    with pytest.raises(LLMRateLimited) as raised:
        await client(max_retries=3, backoff_s=0).decide(request(deadline=time.monotonic() + 25))

    assert len(calls) == 1
    assert raised.value.retry_after == 30


async def test_decision_honors_retry_after_outside_semaphore_and_cancels(monkeypatch):
    replies = iter([(503, {"error": "unavailable"}, {"Retry-After": "3"}), provider_reply()])
    calls = stub_transport(monkeypatch, lambda _: next(replies))
    backing_off = asyncio.Event()
    release = asyncio.Event()
    real_sleep = asyncio.sleep

    async def sleep(delay):
        if delay == 3:
            backing_off.set()
            await release.wait()
        else:
            await real_sleep(delay)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    c = client(max_concurrency=1, max_retries=1, backoff_s=0.25)
    metrics = MetricsCollector()
    retrying = asyncio.create_task(c.decide(request(), metrics))
    try:
        await asyncio.wait_for(backing_off.wait(), timeout=2)
        await asyncio.wait_for(c.decide(request()), timeout=2)
    finally:
        retrying.cancel()
        with pytest.raises(asyncio.CancelledError):
            await retrying

    assert len(calls) == 2
    assert len(metrics.records) == 1
    assert metrics.records[0]["error_kind"] == "cancelled"


async def test_decision_without_provider_usage_stays_unpriced(monkeypatch):
    response = provider_reply()
    del response["usage"]
    stub_transport(monkeypatch, lambda _: response)
    result = await client().decide(request())
    assert result.answers["code"].choice == "Q"
    assert result.usage.cost_usd is None


async def test_bad_output_retry_recovers_and_unknown_cost_stays_unknown(monkeypatch):
    stub_transport(
        monkeypatch, lambda count: provider_reply(choice="foreign" if count == 1 else "Q")
    )

    def unpriced(**kwargs):
        raise ModelNotMappedError("unknown model")

    monkeypatch.setattr("litellm.completion_cost", unpriced)
    metrics = MetricsCollector()

    result = await client().decide(request(), metrics)

    assert result.attempts == 2
    assert result.answers["code"].choice == "Q"
    assert result.usage.input_tokens == 166
    assert result.usage.cost_usd is None
    assert len(metrics.records) == 1
    assert metrics.records[0]["ok"] is True


async def test_transport_retries_route_args_and_deadline_include_semaphore_wait(monkeypatch):
    started = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def decide(**kwargs):
        calls.append(kwargs)
        started.set()
        await release.wait()
        reply = provider_reply(probabilities={"Q": 1.0})
        return DecisionsResponse.model_validate({**reply, "model": kwargs["model"]})

    monkeypatch.setattr("litellm.adecisions", decide)
    monkeypatch.setenv("TEST_DECISION_KEY", "route-key-for-test")
    c = client(max_concurrency=1, max_retries=4)
    metrics = MetricsCollector()
    in_flight = asyncio.create_task(c.decide(request(), metrics))
    try:
        await asyncio.wait_for(started.wait(), timeout=2)
        waiting = request(deadline=time.monotonic() + 0.03)
        with pytest.raises(LLMTimeout):
            await c.decide(waiting, metrics)
        assert len(calls) == 1
        assert calls[0]["num_retries"] == 0
        assert calls[0]["api_key"] == "route-key-for-test"
        assert calls[0]["model"] == "typesafe/jev-1.14.0"
        assert metrics.records[0]["error_kind"] == "timeout"
    finally:
        release.set()
        await in_flight


async def test_fixture_decision_uses_scripted_replies():
    req = request()
    fixture = FixtureClient(replies=lambda received: {
        "code": {"choice": "none", "probabilities": {"Q": 0.25, "none": 0.75}}
    })
    metrics = MetricsCollector()

    result = await fixture.decide(req, metrics)

    assert fixture.received == [req]
    assert fixture.events == [("start", 0), ("end", 0)]
    assert result.answers == {"code": DecisionAnswer("none", {"Q": 0.25, "none": 0.75})}
    assert result.model == "fixture"
    assert len(metrics.records) == 1


async def test_fixture_decision_retries_missing_answers():
    req = request()
    replies = iter([{}, {"code": DecisionAnswer("Q", {"Q": 1.0})}])
    fixture = FixtureClient(replies=lambda _: next(replies))
    metrics = MetricsCollector()

    result = await fixture.decide(req, metrics)

    assert result.attempts == 2
    assert result.answers["code"].choice == "Q"
    assert fixture.received == [req]
    assert len(metrics.records) == 1
