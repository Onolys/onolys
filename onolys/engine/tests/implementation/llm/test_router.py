"""The normal client can use a caller's Router and LiteLLM's offline mock replies."""

import time

import litellm
import pytest
from helpers.litellm_capture import mock_reply
from pydantic import BaseModel

from onolys_engine import ConfigError, LLMConfig, make_client
from onolys_engine.implementation.llm import (
    LLMBadOutput,
    LLMRequest,
    LLMUnavailable,
    Message,
    MetricsCollector,
)
from onolys_engine.implementation.llm.litellm_client import LiteLLMClient
from onolys_engine.implementation.llm.routes import Route

pytestmark = pytest.mark.unit


class Answer(BaseModel):
    answer: str


def request():
    return LLMRequest(
        model="eval-deployment",
        messages=[Message("user", "hello")],
        response_model=Answer,
        max_tokens=80,
        timeout_s=15,
    )


def settings(*, retries=0):
    return LLMConfig(routes={"eval-deployment": Route(
        litellm_id="openai/unpriced-test-model",
        api_key_env="UNSET_EVAL_ROUTER_API_KEY",
        max_output_tokens=100,
        max_retries=retries,
    )})


def router(content='{"answer": "ok"}', *, mock_response=None):
    reply = mock_response if mock_response is not None else {
        "model": "gpt-4o-mini", **mock_reply(content),
    }
    return litellm.Router(
        model_list=[{
            "model_name": "eval-deployment",
            "litellm_params": {
                "model": "openai/gpt-4o-mini",
                "api_key": "offline-test-key",
                "mock_response": reply,
            },
        }],
        num_retries=0,
    )


@pytest.mark.parametrize("factory", [make_client, LiteLLMClient])
async def test_router_alias_uses_existing_parsing_limits_and_usage(factory, monkeypatch, call_log):
    monkeypatch.delenv("UNSET_EVAL_ROUTER_API_KEY", raising=False)
    metrics = MetricsCollector()
    client = factory(settings(), router=router())
    result = await client.send(request(), metrics)
    assert result.parsed == Answer(answer="ok")
    assert result.attempts == 1
    assert result.model == "openai/unpriced-test-model"
    assert (result.usage.input_tokens, result.usage.output_tokens) == (10, 4)
    assert metrics.snapshot()["calls"] == 1
    await call_log.settle(1)
    assert call_log.calls[0]["max_tokens"] == 80


async def test_router_bad_output_uses_existing_retry_and_billable_usage():
    metrics = MetricsCollector()
    client = LiteLLMClient(settings(retries=1), router=router("not json"))
    with pytest.raises(LLMBadOutput):
        await client.send(request(), metrics)
    record = metrics.records[0]
    assert record["attempts"] == 2
    assert record["error_kind"] == "bad_output"
    assert (record["input_tokens"], record["output_tokens"]) == (20, 8)


def test_direct_client_keeps_its_existing_api_key_validation(monkeypatch):
    monkeypatch.delenv("UNSET_EVAL_ROUTER_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="UNSET_EVAL_ROUTER_API_KEY"):
        make_client(settings())


async def test_router_errors_keep_the_existing_typed_error_and_failed_usage():
    metrics = MetricsCollector()
    # A string mock survives Router configuration copies; LiteLLM constructs the error.
    client = LiteLLMClient(
        settings(), router=router(mock_response="litellm.InternalServerError")
    )
    with pytest.raises(LLMUnavailable) as error:
        await client.send(request(), metrics)
    assert error.value.http_status == 500
    assert error.value.error_type == "InternalServerError"
    assert metrics.records[0]["error_kind"] == "unavailable"
    assert metrics.records[0]["input_tokens"] == 0


async def test_router_deadline_prevents_bad_output_retries(call_log):
    metrics = MetricsCollector()
    client = LiteLLMClient(settings(retries=2), router=router("not json"))
    req = request()
    req.deadline = time.monotonic() + 5
    with pytest.raises(LLMBadOutput):
        await client.send(req, metrics)
    await call_log.settle(1)
    assert metrics.records[0]["attempts"] == 1
    assert call_log.calls[0]["litellm_params"]["timeout"] <= 5
    assert call_log.calls[0]["max_retries"] == 0
