"""Observe what `LiteLLMClient` sends, with LiteLLM's own test hooks and no network.

Routes carry LiteLLM's documented `mock_response` (reply or exception) and `mock_delay` in
`extra_params`; LiteLLM then answers without a provider call. `CallLog` is a LiteLLM
`CustomLogger`: after each successful call it holds the messages and parameters LiteLLM built
for the provider.
"""

import asyncio

import litellm
from litellm.integrations.custom_logger import CustomLogger

from onolys_engine.implementation.llm import LiteLLMClient, LLMConfig
from onolys_engine.implementation.llm.routes import Route

OK = '{"answer": "ok"}'


def mock_reply(content: str = OK, *, finish_reason: str = "stop", **usage) -> dict:
    """A LiteLLM mock reply: the content, finish reason and token usage the provider returned."""
    tokens = {"prompt_tokens": 10, "completion_tokens": 4, **usage}
    return {
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {"role": "assistant", "content": content},
            }
        ],
        "usage": tokens,
    }


def route(mock=None, **kw) -> Route:
    """A route answered by LiteLLM's mock. `kw` are Route fields; `mock_delay` etc. may be
    given in `extra_params`."""
    extra = dict(kw.pop("extra_params", {}))
    litellm_id = kw.pop("litellm_id", "openai/unpriced-test-model")
    mock = mock_reply() if mock is None else mock
    if isinstance(mock, dict):
        mock = {"model": litellm_id, **mock}  # the model a provider reply names (prices it)
    extra["mock_response"] = mock
    base = dict(
        litellm_id=litellm_id,
        max_retries=0,
        backoff_s=0,
        timeout_s=30,
        max_output_tokens=500,
        max_concurrency=8,
        extra_params=extra,
    )
    return Route(**{**base, **kw})


def client(routes: dict[str, Route] | None = None) -> LiteLLMClient:
    return LiteLLMClient(LLMConfig(routes=routes or {"mid": route()}))


class CallLog(CustomLogger):
    """The parameters of every call LiteLLM completed, in completion order."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[dict] = []
        self.spans: list[tuple] = []

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        self.calls.append(kwargs)
        self.spans.append((start_time, end_time))

    async def settle(self, count: int) -> None:
        """Wait until `count` calls were logged (LiteLLM logs just after returning)."""
        for _ in range(200):
            if len(self.calls) >= count:
                return
            await asyncio.sleep(0.01)
        raise AssertionError(f"expected {count} logged calls, saw {len(self.calls)}")

    def peak_overlap(self) -> int:
        events = sorted([(s, 1) for s, _ in self.spans] + [(e, -1) for _, e in self.spans])
        peak = active = 0
        for _, step in events:
            active += step
            peak = max(peak, active)
        return peak


LOG = CallLog()
litellm.callbacks = [LOG]  # registered once, before the first call (LiteLLM caches the list)


def fresh_log() -> CallLog:
    LOG.calls.clear()
    LOG.spans.clear()
    return LOG
