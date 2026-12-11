"""Offline coverage for credentials on pinned Eval routes."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from onolys_engine import ConfigError, Route

from onolys_eval_backend.cell_worker import CellWorker
from onolys_eval_backend.eval_cells import RouteSnapshot


@pytest.fixture
def cell():
    return SimpleNamespace(route_snapshot=RouteSnapshot(route=Route(
        litellm_id="anthropic/claude-sonnet-5-5",
        api_key_env="ANTHROPIC_API_KEY",
        max_retries=0,
    )))


def test_router_uses_the_key_from_the_pinned_route_environment(monkeypatch, cell):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "offline-test-key")
    requests = []

    async def send(_client, request, *args, **kwargs):
        requests.append(request)
        return httpx.Response(200, request=request, json={
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5-5",
            "content": [{"type": "text", "text": "ok"}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 1, "output_tokens": 1},
        })

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    worker = CellWorker(None)
    worker._llm(cell)
    asyncio.run(worker.llm_router.acompletion(
        model=cell.route_snapshot.alias,
        messages=[{"role": "user", "content": "Synthetic test"}],
        max_tokens=4,
        num_retries=0,
    ))
    assert len(requests) == 1
    assert requests[0].url.path == "/v1/messages"
    assert requests[0].headers["x-api-key"] == "offline-test-key"


@pytest.mark.parametrize("value", [None, ""])
def test_router_rejects_a_missing_configured_key(monkeypatch, cell, value):
    if value is None:
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    else:
        monkeypatch.setenv("ANTHROPIC_API_KEY", value)

    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        CellWorker(None)._llm(cell)
