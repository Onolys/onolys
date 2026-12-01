"""Task queue: Cloud Tasks for configured services and in-process delivery locally.

Task names make enqueue idempotent inside Cloud Tasks' dedup window: `{sid}-validate`,
`{sid}-transcribe`, `{sid}-poll-{n}`, `{sid}-recover-{owner}` (the last two are `transcribe` tasks
named by their `key`), `{run_id}-run`, `{sid}-delete[-{epoch_s}]`,
`{sid}-interview-sweep[-{n}]` (`sid` holds the interview id there), `reset-{key}`
(password-reset email: `key` is an opaque request key; retries retain the same name,
which never carries the address). A user-visible retry of a step adds `-r{retry}` (validate,
transcribe, polls, recoveries) so Cloud Tasks does not drop it as a repeat.
The payload carries the request id (never any text); the one exception is `reset-email`, whose
`email` is the delivery address (Cloud Tasks stores it only until the task is delivered; no log
line carries it).
`enqueue` is sync: routes and handlers run in threadpool workers.
"""

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from urllib.parse import urlsplit

from pydantic import BaseModel

from onolys_api import logs
from onolys_api.config import Settings
from onolys_api.constants import DISPATCH_DEADLINE_S, MAX_ATTEMPTS, TaskKind


class TaskPayload(BaseModel):
    kind: TaskKind
    uid: str
    sid: str
    run_id: str | None = None
    n: int | None = None  # transcribe: delivery number (0 submits); delete: enqueue time (epoch s)
    request_id: str | None = None
    retry: int = 0  # the session's `retry_count` when a user-visible retry enqueued it
    email: str | None = None  # `reset-email` only: the delivery address (never logged)
    key: str | None = None  # `reset-email`: opaque request key; `transcribe`: the delivery's name


def task_name(p: TaskPayload) -> str:
    if p.kind == "reset-email":
        if not p.key:
            raise ValueError("reset-email task needs key")
        return f"reset-{p.key}"
    if p.kind == "run":
        if not p.run_id:
            raise ValueError("run task needs run_id")
        return f"{p.run_id}-run"
    # a user-visible retry re-enters a step whose task name Cloud Tasks has already seen: its
    # tasks (and the polls after it) carry the retry number so the name is new
    suffix = f"-r{p.retry}" if p.retry else ""
    if p.kind == "transcribe" and p.key:  # a later delivery of the STT chain: "poll-3", "recover-x"
        return f"{p.sid}-{p.key}{suffix}"
    if p.kind == "interview-sweep" and p.n:
        return f"{p.sid}-interview-sweep-{p.n}"  # a re-check: the first sweep's name is spent
    if p.kind == "delete" and p.n:
        return f"{p.sid}-delete-{p.n}"  # a repeated DELETE: the first task's name is spent
    return f"{p.sid}-{p.kind}{suffix}"


class Queue[T](Protocol):
    """What callers depend on: queue one payload for delivery after `delay_s` seconds.

    Every transport has this one signature: `InProcessQueue` and `HttpTaskQueue` are generic over
    the payload, so a caller (the product, the eval repo) holds a `Queue[ItsPayload]` and never
    branches on the transport. Queueing a name that is already known is a silent no-op."""

    def enqueue(self, payload: T, delay_s: float = 0.0) -> None: ...


TaskQueue = Queue[TaskPayload]


@dataclass(frozen=True)
class HttpTask:
    """One task as Cloud Tasks delivers it: a name (the deduplication id), a path on the worker
    host, a JSON body and the dispatch deadline."""

    name: str
    path: str
    body: bytes
    deadline_s: int = DISPATCH_DEADLINE_S


class HttpTaskQueue[T]:
    """Deliver caller-owned payloads through an explicitly configured HTTP/OIDC target.

    `to_task` turns a payload into its `HttpTask`; `on_duplicate` hears of a payload whose name
    Cloud Tasks already knows."""

    def __init__(
        self, *, project: str, region: str, queue: str, worker_url: str,
        invoker_email: str, audience: str, to_task: Callable[[T], HttpTask],
        on_duplicate: Callable[[T], None] | None = None, client=None,
    ) -> None:
        if not re.fullmatch(r"[A-Za-z0-9-]{1,100}", queue):
            raise ValueError("TASKS_QUEUE must be a short queue name")
        self.project, self.region, self.queue = project, region, queue
        self.worker_url = worker_url.rstrip("/")
        self.invoker_email, self.audience = invoker_email, audience
        self._to_task = to_task
        self._on_duplicate = on_duplicate
        self.client = client

    def _get_client(self):
        if self.client is None:
            from google.cloud import tasks_v2

            self.client = tasks_v2.CloudTasksClient()
        return self.client

    def enqueue(self, payload: T, delay_s: float = 0.0) -> None:
        """Create the payload's task; a name Cloud Tasks already knows is not an error."""
        from google.api_core.exceptions import AlreadyExists
        from google.protobuf import duration_pb2, timestamp_pb2

        spec = self._to_task(payload)
        if re.fullmatch(r"[A-Za-z0-9_-]{1,500}", spec.name) is None:
            raise ValueError("Task name must be a safe task ID")
        path = spec.path
        parts = urlsplit(path)
        if (
            not path.startswith("/") or parts.netloc or parts.scheme
            or "?" in path or "#" in path or "\\" in path
            or any(c.isspace() or ord(c) < 32 for c in path)
        ):
            raise ValueError("Task path must be relative to the configured worker host")
        client = self._get_client()
        parent = client.queue_path(self.project, self.region, self.queue)
        task: dict = {
            "name": f"{parent}/tasks/{spec.name}",
            "http_request": {
                "http_method": "POST",
                "url": f"{self.worker_url}{path}",
                "headers": {"Content-Type": "application/json"},
                "body": spec.body,
                "oidc_token": {
                    "service_account_email": self.invoker_email, "audience": self.audience,
                },
            },
            "dispatch_deadline": duration_pb2.Duration(seconds=spec.deadline_s),
        }
        if delay_s > 0:
            ts = timestamp_pb2.Timestamp()
            ts.FromDatetime(datetime.now(UTC) + timedelta(seconds=delay_s))
            task["schedule_time"] = ts
        try:
            client.create_task(request={"parent": parent, "task": task})
        except AlreadyExists:
            if self._on_duplicate is not None:
                self._on_duplicate(payload)


def _product_task(payload: TaskPayload) -> HttpTask:
    return HttpTask(
        task_name(payload), f"/tasks/{payload.kind}", payload.model_dump_json().encode()
    )


def _log_duplicate(payload: TaskPayload) -> None:
    logs.emit(
        "task_deduplicated", session_id=payload.sid, step=payload.kind,
        request_id=payload.request_id,
    )


class CloudTasksQueue(HttpTaskQueue[TaskPayload]):
    """The product's task names, payloads and deduplication logs over the shared transport."""

    def __init__(self, settings: Settings, client=None) -> None:
        super().__init__(
            project=settings.gcp_project, region=settings.region, queue=settings.tasks_queue,
            worker_url=settings.worker_url, invoker_email=settings.tasks_sa,
            audience=settings.worker_url, to_task=_product_task, on_duplicate=_log_duplicate,
            client=client,
        )


type Dispatcher[T] = Callable[[T, int], int]  # (payload, retry_count) -> HTTP status


class InProcessQueue[T]:
    """Combined/local/test queue: calls the handler wrapper directly, no HTTP. It supplies the
    Cloud Tasks behavior (name dedup, one retry on 5xx), which is the queue's job, not the app's.

    `auto=True` (local development) delivers each task on a background
    timer; otherwise tasks wait in `pending` until `drain()` (tests)."""

    def __init__(
        self, dispatcher: Dispatcher[T] | None = None, auto: bool = False,
        *, task_name_fn: Callable[[T], str] | None = None,
    ) -> None:
        self.dispatcher = dispatcher
        self.auto = auto
        self._task_name = task_name if task_name_fn is None else task_name_fn
        self.pending: list[T] = []
        self.seen: set[str] = set()
        self._lock = threading.Lock()

    def bind(self, dispatcher: Dispatcher[T]) -> None:
        self.dispatcher = dispatcher

    def enqueue(self, payload: T, delay_s: float = 0.0) -> None:
        name = self._task_name(payload)
        with self._lock:
            if name in self.seen:
                return
            self.seen.add(name)
            if not self.auto:
                self.pending.append(payload)
                return
        timer = threading.Timer(delay_s, self.deliver, args=(payload,))
        timer.daemon = True
        timer.start()

    def deliver(self, payload: T) -> int:
        if self.dispatcher is None:
            raise RuntimeError("no dispatcher bound")
        retry = 0
        while True:
            status = self.dispatcher(payload, retry)
            if 200 <= status < 300 or retry + 1 >= MAX_ATTEMPTS:
                return status
            retry += 1

    def drain(self, limit: int = 100) -> None:
        """Deliver pending tasks (including ones they enqueue) in order; delays are ignored."""
        for _ in range(limit):
            with self._lock:
                if not self.pending:
                    return
                payload = self.pending.pop(0)
            self.deliver(payload)
        raise RuntimeError("drain limit reached")


def build_queue(settings: Settings) -> TaskQueue:
    if settings.service_mode != "combined" and settings.tasks_queue:
        return CloudTasksQueue(settings)
    return InProcessQueue(auto=settings.env == "local" and settings.service_mode != "voice")
