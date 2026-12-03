"""The generic part of a speech-to-text job that runs as a chain of queued deliveries.

One delivery does one step: submit the job to the provider (once, under a short lease so a dead
submitter is recovered), or poll it. A poll queues the next delivery before it asks the provider,
so a poll that dies cannot break the chain. The caller owns persistence, queue names and what a
finished, expired or failed job means: this module holds no collection names, paths or states.

`SttPollChain.deliver` is the whole chain for a caller that stores the job as one record with
compare-and-set updates. The product and the eval repo both run it, so there is one chain.
"""

import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

from onolys_api.external.stt.types import SttAdapter, SttCompletion
from onolys_api.utils.constants import STT_POLL_INTERVAL_S, STT_START_LEASE_S


class SttEnqueueError(Exception):
    """Queueing the next delivery failed. Keep the delivery retryable: do not fail the job."""


@dataclass(frozen=True)
class SttPoll:
    """One poll. `expired`: still pending and the time budget left no next delivery queued."""

    completion: SttCompletion | None
    expired: bool


async def poll_job(
    adapter: SttAdapter,
    handle: str,
    *,
    elapsed_s: float,
    budget_s: float,
    enqueue_next: Callable[[], Awaitable[None]],
) -> SttPoll:
    """Queue the next delivery before polling, then poll once.

    Queueing first means a poll that dies cannot break the chain. A result that is ready at the
    time limit is still taken. Pending at the limit sets `expired`: nothing was queued. Enqueue
    and provider errors propagate unchanged.
    """
    if elapsed_s < budget_s:
        await enqueue_next()
    completion = await adapter.poll(handle)
    return SttPoll(completion=completion, expired=completion is None and elapsed_s >= budget_s)


@dataclass(frozen=True)
class SttJob:
    """What the caller has stored about one job, as read at the start of a delivery.

    `queued_at` starts the time budget. `start_owner` and `start_until` are the submission
    lease: while it is valid and there is no `handle`, only its owner may submit.
    """

    queued_at: datetime
    handle: str | None = None
    start_owner: str | None = None
    start_until: datetime | None = None


@dataclass(frozen=True)
class SttDelivery:
    """What a delivery did. The caller maps each state onto its own job record.

    done: `completion` is ready. pending: still running, next delivery queued. started: handle
    stored, first poll queued. recovering: another submitter holds the lease, retry queued.
    expired: out of time, nothing queued. lost: another delivery changed the job first.
    """

    state: Literal["done", "pending", "started", "recovering", "expired", "lost"]
    completion: SttCompletion | None = None


# Queue a delivery: (poll number for its payload, delay in seconds, unique name suffix such as
# "poll-3" or "recover-<owner>" for the caller to turn into a deduplicated task name).
EnqueueDelivery = Callable[[int, float, str], Awaitable[None]]


class SttPollChain:
    """Drive one job through submit, recovery and polling, one step per delivery.

    The caller supplies the persistence and queue as callbacks:
    `claim_start(job, owner, until)` and `publish_handle(job, handle)` must each apply only if
    the stored job still equals `job` (compare-and-set) and return whether they applied;
    `enqueue` queues a delivery. A failing `enqueue` raises `SttEnqueueError`; every other
    error comes from the provider or the caller's own callbacks, unchanged.
    """

    def __init__(
        self,
        adapter: SttAdapter,
        *,
        budget_s: float,
        claim_start: Callable[[SttJob, str, datetime], Awaitable[bool]],
        publish_handle: Callable[[SttJob, str], Awaitable[bool]],
        enqueue: EnqueueDelivery,
        lease_s: float = STT_START_LEASE_S,
        poll_interval_s: float = STT_POLL_INTERVAL_S,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._adapter = adapter
        self._budget_s = budget_s
        self._claim_start = claim_start
        self._publish_handle = publish_handle
        self._enqueue = enqueue
        self._lease_s = lease_s
        self._interval_s = poll_interval_s
        self._now = now

    async def _queue(self, n: int, delay_s: float, name: str) -> None:
        """Wrap delivery scheduling failures so the caller can retry the current task."""
        try:
            await self._enqueue(n, delay_s, name)
        except Exception as exc:
            raise SttEnqueueError from exc

    async def _queue_poll(self, n: int) -> None:
        """Schedule the next numbered check after the configured polling interval."""
        await self._queue(n, self._interval_s, f"poll-{n}")

    async def deliver(
        self, job: SttJob, n: int, start: Callable[[], Awaitable[str]]
    ) -> SttDelivery:
        """Run delivery `n` of `job`. `start` submits it to the provider and returns the handle."""
        now = self._now()
        elapsed = (now - job.queued_at).total_seconds()
        if elapsed > self._budget_s:
            return SttDelivery("expired")
        if job.handle is None and job.start_until is not None and job.start_until > now:
            # A dead submitter is recovered only after its lease expires, under a fresh name.
            delay = max(1, math.ceil((job.start_until - now).total_seconds()))
            await self._queue(n, delay, f"recover-{job.start_owner}")
            return SttDelivery("recovering")
        if job.handle is None:
            owner, until = uuid4().hex, now + timedelta(seconds=self._lease_s)
            if not await self._claim_start(job, owner, until):
                return SttDelivery("lost")
            job = replace(job, start_owner=owner, start_until=until)
            handle = await start()
            if not await self._publish_handle(job, handle):
                return SttDelivery("lost")
            # The handle is durable before the first poll is queued.
            await self._queue_poll(n + 1)
            return SttDelivery("started")
        polled = await poll_job(
            self._adapter,
            job.handle,
            elapsed_s=elapsed,
            budget_s=self._budget_s,
            enqueue_next=lambda: self._queue_poll(n + 1),
        )
        if polled.completion is not None:
            return SttDelivery("done", polled.completion)
        return SttDelivery("expired" if polled.expired else "pending")
