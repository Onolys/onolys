"""One delivery of an STT job: submit under a lease, recover a dead submitter, poll, time out."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import create_autospec

import pytest
from onolys_engine import SttRun, Transcript

from onolys_api.external.stt.chain import SttEnqueueError, SttJob, SttPollChain, poll_job
from onolys_api.external.stt.types import SttAdapter, SttCompletion
from onolys_api.utils.error_codes import ErrorCode
from onolys_api.utils.errors import AdapterError

pytestmark = pytest.mark.unit

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
BUDGET_S = 600
COMPLETION = SttCompletion(
    transcript=Transcript(turns=[]),
    run=SttRun(provider="fixture", model="fixture", language_requested="auto", adapter_version="1"),
)


class Harness:
    """Callbacks that record what the chain asked of its caller."""

    def __init__(self, *, claims=True, publishes=True, enqueue_error=None):
        self.adapter = create_autospec(SttAdapter, instance=True)
        self.claims = claims
        self.publishes = publishes
        self.enqueue_error = enqueue_error
        self.events = []

    async def claim_start(self, job, owner, until):
        self.events.append(("claim", job, owner, until))
        return self.claims

    async def publish_handle(self, job, handle):
        self.events.append(("publish", job, handle))
        return self.publishes

    async def enqueue(self, n, delay_s, name):
        if self.enqueue_error is not None:
            raise self.enqueue_error
        self.events.append(("enqueue", n, delay_s, name))

    async def start(self):
        self.events.append(("start",))
        return "handle-1"

    def chain(self, now=NOW):
        return SttPollChain(
            self.adapter,
            budget_s=BUDGET_S,
            claim_start=self.claim_start,
            publish_handle=self.publish_handle,
            enqueue=self.enqueue,
            lease_s=120,
            poll_interval_s=15,
            now=lambda: now,
        )

    def kinds(self):
        return [event[0] for event in self.events]


def job(**fields):
    return SttJob(queued_at=NOW - timedelta(seconds=30), **fields)


async def test_first_delivery_claims_submits_publishes_then_queues_first_poll():
    h = Harness()
    result = await h.chain().deliver(job(), 0, h.start)
    assert result.state == "started"
    assert h.kinds() == ["claim", "start", "publish", "enqueue"]
    _, claimed, owner, until = h.events[0]
    assert claimed == job() and until == NOW + timedelta(seconds=120)
    _, published, handle = h.events[2]
    assert published == job(start_owner=owner, start_until=until) and handle == "handle-1"
    assert h.events[3] == ("enqueue", 1, 15, "poll-1")
    h.adapter.poll.assert_not_called()


async def test_lost_claim_does_not_submit():
    h = Harness(claims=False)
    assert (await h.chain().deliver(job(), 0, h.start)).state == "lost"
    assert h.kinds() == ["claim"]


async def test_lost_publish_queues_nothing():
    h = Harness(publishes=False)
    assert (await h.chain().deliver(job(), 0, h.start)).state == "lost"
    assert h.kinds() == ["claim", "start", "publish"]


async def test_provider_start_error_propagates_without_publishing():
    h = Harness()
    failure = AdapterError(ErrorCode.UPSTREAM_UNAVAILABLE)

    async def start():
        raise failure

    with pytest.raises(AdapterError) as caught:
        await h.chain().deliver(job(), 0, start)
    assert caught.value is failure
    assert h.kinds() == ["claim"]


async def test_live_lease_queues_recovery_after_it_expires_and_does_not_submit():
    h = Harness()
    live = job(start_owner="dead", start_until=NOW + timedelta(seconds=40.2))
    result = await h.chain().deliver(live, 3, h.start)
    assert result.state == "recovering"
    assert h.events == [("enqueue", 3, 41, "recover-dead")]


async def test_expired_lease_is_taken_over():
    h = Harness()
    stale = job(start_owner="dead", start_until=NOW - timedelta(seconds=1))
    assert (await h.chain().deliver(stale, 3, h.start)).state == "started"
    assert h.events[0][1] == stale and h.events[0][2] != "dead"
    assert h.events[-1] == ("enqueue", 4, 15, "poll-4")


async def test_poll_returns_completion_after_queueing_next_delivery():
    h = Harness()
    h.adapter.poll.return_value = COMPLETION
    result = await h.chain().deliver(job(handle="h"), 2, h.start)
    assert result.state == "done" and result.completion is COMPLETION
    assert h.events == [("enqueue", 3, 15, "poll-3")]
    h.adapter.poll.assert_awaited_once_with("h")


async def test_pending_poll_leaves_the_next_delivery_queued():
    h = Harness()
    h.adapter.poll.return_value = None
    result = await h.chain().deliver(job(handle="h"), 2, h.start)
    assert result.state == "pending" and result.completion is None
    assert h.events == [("enqueue", 3, 15, "poll-3")]


async def test_job_past_its_budget_is_expired_without_provider_or_queue_calls():
    h = Harness()
    old = SttJob(queued_at=NOW - timedelta(seconds=BUDGET_S + 1), handle="h")
    assert (await h.chain().deliver(old, 9, h.start)).state == "expired"
    assert h.events == []
    h.adapter.poll.assert_not_called()


async def test_final_poll_at_the_budget_can_finish_and_a_pending_one_expires():
    h = Harness()
    at_budget = SttJob(queued_at=NOW - timedelta(seconds=BUDGET_S), handle="h")
    h.adapter.poll.return_value = None
    assert (await h.chain().deliver(at_budget, 9, h.start)).state == "expired"
    h.adapter.poll.return_value = COMPLETION
    assert (await h.chain().deliver(at_budget, 9, h.start)).state == "done"
    assert h.events == []  # no next delivery is queued once the budget is spent


async def test_failed_enqueue_is_distinguishable_and_stops_before_the_provider_poll():
    failure = RuntimeError("queue down")
    h = Harness(enqueue_error=failure)
    with pytest.raises(SttEnqueueError) as caught:
        await h.chain().deliver(job(handle="h"), 2, h.start)
    assert caught.value.__cause__ is failure
    h.adapter.poll.assert_not_called()


async def test_failed_enqueue_after_submit_keeps_the_stored_handle():
    h = Harness(enqueue_error=RuntimeError("queue down"))
    with pytest.raises(SttEnqueueError):
        await h.chain().deliver(job(), 0, h.start)
    assert h.kinds() == ["claim", "start", "publish"]


async def test_provider_poll_error_propagates_unchanged():
    h = Harness()
    failure = AdapterError(ErrorCode.UPSTREAM_UNAVAILABLE)
    h.adapter.poll.side_effect = failure
    with pytest.raises(AdapterError) as caught:
        await h.chain().deliver(job(handle="h"), 2, h.start)
    assert caught.value is failure
    assert h.kinds() == ["enqueue"]


@pytest.mark.parametrize(
    "elapsed, completion, expired",
    [(59, None, False), (60, None, True), (60, COMPLETION, False)],
)
async def test_poll_job_reports_a_spent_budget_only_while_pending(elapsed, completion, expired):
    adapter = create_autospec(SttAdapter, instance=True)
    adapter.poll.return_value = completion

    async def enqueue_next():
        pass

    result = await poll_job(adapter, "h", elapsed_s=elapsed, budget_s=60, enqueue_next=enqueue_next)
    assert result.completion is completion and result.expired is expired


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
    result = await poll_job(
        adapter, "opaque-handle", elapsed_s=elapsed, budget_s=60, enqueue_next=enqueue_next
    )
    assert result.completion is completion and result.expired is False
    assert events == (["enqueue-started", "enqueued", "polled"] if queued else ["polled"])
    adapter.poll.assert_awaited_once_with("opaque-handle")
    adapter.start.assert_not_called()


async def test_enqueue_error_prevents_provider_poll_and_propagates_unchanged():
    adapter = create_autospec(SttAdapter, instance=True)
    failure = RuntimeError("task delivery unavailable")

    async def enqueue_next():
        raise failure

    with pytest.raises(RuntimeError) as caught:
        await poll_job(adapter, "handle", elapsed_s=1, budget_s=60, enqueue_next=enqueue_next)
    assert caught.value is failure
    adapter.poll.assert_not_called()


async def test_provider_error_keeps_followup_queued_and_propagates_unchanged():
    adapter = create_autospec(SttAdapter, instance=True)
    failure = AdapterError(ErrorCode.UPSTREAM_UNAVAILABLE)
    adapter.poll.side_effect = failure
    queued = []

    async def enqueue_next():
        queued.append(True)

    with pytest.raises(AdapterError) as caught:
        await poll_job(adapter, "handle", elapsed_s=1, budget_s=60, enqueue_next=enqueue_next)
    assert caught.value is failure
    assert queued == [True]


@pytest.mark.parametrize("elapsed, expected_queued", [(59, [True]), (60, [])])
async def test_pending_result_leaves_timeout_and_next_delivery_to_caller(elapsed, expected_queued):
    adapter = create_autospec(SttAdapter, instance=True)
    adapter.poll.return_value = None
    queued = []

    async def enqueue_next():
        queued.append(True)

    result = await poll_job(
        adapter, "handle", elapsed_s=elapsed, budget_s=60, enqueue_next=enqueue_next
    )
    assert result.completion is None and result.expired is (not expected_queued)
    assert queued == expected_queued
    adapter.poll.assert_awaited_once_with("handle")
