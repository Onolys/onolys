"""Exercise the decision seam and LiteLLM's TypeSafe adapter without a network."""

import asyncio
import time

import httpx
import pytest
from litellm.llms.custom_httpx.http_handler import AsyncHTTPHandler

from onolys_engine.llm import (
    DecisionAnswer,
    DecisionQuestion,
    DecisionRequest,
    FixtureClient,
    LiteLLMClient,
    LLMBadOutput,
    LLMConfig,
    LLMTimeout,
    MetricsCollector,
)
from onolys_engine.llm.routes import Route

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
    return LiteLLMClient(LLMConfig(llm_mode="live", routes={"classifier": route}))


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
        return httpx.Response(200, json=response(len(calls)), request=httpx.Request("POST", url))

    monkeypatch.setattr(AsyncHTTPHandler, "post", post)
    return calls


async def test_decision_uses_typesafe_transport_and_records_usage(monkeypatch):
    calls = stub_transport(monkeypatch, lambda _: provider_reply())
    metrics = MetricsCollector()

    result = await client(max_retries=3).decide(request(), metrics)

    assert result.answers == {"code": DecisionAnswer("Q", {"Q": 0.75, "none": 0.25})}
    assert result.model == "typesafe/jev-1.14.0"
    assert result.attempts == 1
    assert (result.usage.input_tokens, result.usage.output_tokens) == (83, 1)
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
    ],
    ids=["missing-answer", "unknown-choice", "empty-probabilities", "unknown-probability-label"],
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


async def test_bad_output_retry_recovers_and_unknown_cost_stays_unknown(monkeypatch):
    stub_transport(
        monkeypatch, lambda count: provider_reply(choice="foreign" if count == 1 else "Q")
    )

    def unpriced(**kwargs):
        raise ValueError("unknown model")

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
        return {
            "answers": [{
                "type": "choice", "name": "code", "choice": "Q",
                "probabilities": [{"value": "Q", "probability": 1.0}],
            }],
            "usage": {"input_tokens": 83, "output_tokens": 1},
        }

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
        assert calls[0]["num_retries"] == 4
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
