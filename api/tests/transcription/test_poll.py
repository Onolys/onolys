"""One poll shares delivery ordering without owning the caller's persistence or failures."""

import asyncio
from unittest.mock import create_autospec

import pytest
from onolys_engine import Transcript

from onolys_api.errors import AdapterError
from onolys_api.transcription import SttAdapter, SttCompletion, SttRun, poll_stt

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("elapsed, queued", [(0, True), (59.9, True), (60, False), (61, False)])
async def test_poll_queues_before_provider_and_accepts_ready_result_at_deadline(elapsed, queued):
    events = []
    completion = SttCompletion(
        transcript=Transcript(turns=[]),
        run=SttRun(
            provider="fixture", model="fixture", language_requested="auto", adapter_version="1"
        ),
    )
    adapter = create_autospec(SttAdapter, instance=True)

    async def enqueue_next():
        events.append("enqueue-started")
        await asyncio.sleep(0)
        events.append("enqueued")

    async def provider_poll(handle):
        events.append("polled")
        return completion

    adapter.poll.side_effect = provider_poll
    result = await poll_stt(
        adapter, "opaque-handle", elapsed_s=elapsed, budget_s=60, enqueue_next=enqueue_next
    )
    assert result is completion
    assert events == (["enqueue-started", "enqueued", "polled"] if queued else ["polled"])
    adapter.poll.assert_awaited_once_with("opaque-handle")
    adapter.start.assert_not_called()


async def test_enqueue_error_prevents_provider_poll_and_propagates_unchanged():
    adapter = create_autospec(SttAdapter, instance=True)
    failure = RuntimeError("task delivery unavailable")

    async def enqueue_next():
        raise failure

    with pytest.raises(RuntimeError) as caught:
        await poll_stt(adapter, "handle", elapsed_s=1, budget_s=60, enqueue_next=enqueue_next)
    assert caught.value is failure
    adapter.poll.assert_not_called()


async def test_provider_error_keeps_followup_queued_and_propagates_unchanged():
    adapter = create_autospec(SttAdapter, instance=True)
    failure = AdapterError("upstream_unavailable")
    adapter.poll.side_effect = failure
    queued = []

    async def enqueue_next():
        queued.append(True)

    with pytest.raises(AdapterError) as caught:
        await poll_stt(adapter, "handle", elapsed_s=1, budget_s=60, enqueue_next=enqueue_next)
    assert caught.value is failure
    assert queued == [True]


@pytest.mark.parametrize("elapsed, expected_queued", [(59, [True]), (60, [])])
async def test_pending_result_leaves_timeout_and_next_delivery_to_caller(elapsed, expected_queued):
    adapter = create_autospec(SttAdapter, instance=True)
    adapter.poll.return_value = None
    queued = []

    async def enqueue_next():
        queued.append(True)

    result = await poll_stt(
        adapter, "handle", elapsed_s=elapsed, budget_s=60, enqueue_next=enqueue_next
    )
    assert result is None
    assert queued == expected_queued
    adapter.poll.assert_awaited_once_with("handle")
