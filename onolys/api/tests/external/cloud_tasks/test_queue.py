"""Shared queues keep payload ownership separate from delivery and deduplication."""

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from google.api_core.exceptions import AlreadyExists, ServiceUnavailable

from onolys_api.external.cloud_tasks.queue import (
    CloudTasksQueue,
    HttpTask,
    HttpTaskQueue,
    InProcessQueue,
    Queue,
    TaskPayload,
)
from onolys_api.tasks.handlers import task_name
from onolys_api.utils import log
from onolys_api.utils.config import Settings


def http_queue(client=None, **overrides):
    return HttpTaskQueue[HttpTask](**{
        "project": "eval-project",
        "region": "europe-west1",
        "queue": "eval-cells",
        "worker_url": "https://worker.example",
        "invoker_email": "tasks@eval-project.iam.gserviceaccount.com",
        "audience": "https://configured-audience.example",
        "to_task": lambda task: task,
        "client": client,
        **overrides,
    })


def test_http_queue_keeps_explicit_identity_payload_and_deadline():
    client = MagicMock()
    client.queue_path.return_value = "projects/p/locations/r/queues/q"
    queue = http_queue(client)
    before = datetime.now(UTC).timestamp()
    queue.enqueue(
        HttpTask("cell-123", "/internal/tasks/cell", b'{"cell_id":"123"}', deadline_s=1200),
        delay_s=15,
    )
    after = datetime.now(UTC).timestamp()
    client.queue_path.assert_called_once_with("eval-project", "europe-west1", "eval-cells")
    request = client.create_task.call_args.kwargs["request"]
    assert request["parent"] == "projects/p/locations/r/queues/q"
    task = request["task"]
    assert task["name"] == "projects/p/locations/r/queues/q/tasks/cell-123"
    assert task["dispatch_deadline"].seconds == 1200
    assert before + 15 <= task["schedule_time"].ToDatetime(tzinfo=UTC).timestamp() <= after + 15
    assert task["http_request"] == {
        "http_method": "POST",
        "url": "https://worker.example/internal/tasks/cell",
        "headers": {"Content-Type": "application/json"},
        "body": b'{"cell_id":"123"}',
        "oidc_token": {
            "service_account_email": "tasks@eval-project.iam.gserviceaccount.com",
            "audience": "https://configured-audience.example",
        },
    }


def test_http_queue_reports_deduplication():
    client = MagicMock()
    parent = "projects/p/locations/r/queues/q"
    duplicates = []
    client.queue_path.return_value = parent
    queue = http_queue(client, queue="q", on_duplicate=duplicates.append)
    client.create_task.side_effect = AlreadyExists("duplicate")
    task = HttpTask("stable-id", "/tasks/cell", b"{}")
    queue.enqueue(task)
    assert duplicates == [task]
    client.queue_path.assert_called_once_with("eval-project", "europe-west1", "q")
    request = client.create_task.call_args.kwargs["request"]
    assert request["parent"] == parent
    assert "schedule_time" not in request["task"]
    client.create_task.side_effect = ServiceUnavailable("temporarily unavailable")
    with pytest.raises(ServiceUnavailable):
        queue.enqueue(task)


@pytest.mark.parametrize("name", ["projects/p/locations/r/queues/q", "has_underscore", "x" * 101])
def test_http_queue_requires_a_short_valid_queue_name(name):
    client = MagicMock()
    with pytest.raises(ValueError, match="short queue name"):
        http_queue(client, queue=name)
    client.create_task.assert_not_called()


@pytest.mark.parametrize("path", [
    "https://another.example/tasks/cell", "//another.example/tasks/cell", "tasks/cell",
    "/\\another.example", "/tasks/cell?next=elsewhere", "/tasks/cell#fragment", "/tasks/ cell",
])
def test_http_queue_only_accepts_paths_under_its_worker_host(path):
    client = MagicMock()
    with pytest.raises(ValueError):
        http_queue(client).enqueue(HttpTask("stable-id", path, b"{}"))
    client.create_task.assert_not_called()


@pytest.mark.parametrize("name", ["", "../other", "another/tasks/task", "has spaces", "x" * 501])
def test_http_queue_requires_safe_stable_task_id(name):
    client = MagicMock()
    with pytest.raises(ValueError):
        http_queue(client).enqueue(HttpTask(name, "/tasks/cell", b"{}"))
    client.create_task.assert_not_called()


def test_product_wrapper_retains_dedup_metadata(monkeypatch):
    events = []
    monkeypatch.setattr(log, "emit", lambda event, **fields: events.append((event, fields)))
    client = MagicMock()
    client.create_task.side_effect = AlreadyExists("duplicate")
    settings = Settings(
        tasks_queue="q",
        tasks_sa="tasks@p.iam.gserviceaccount.com",
        worker_url="https://worker.example",
    )
    name = MagicMock(wraps=task_name)
    queue = CloudTasksQueue(settings, task_name_fn=name, client=client)
    payload = TaskPayload(kind="transcribe", uid="u", sid="s", n=2, key="poll-2", request_id="req", retry=1)
    queue.enqueue(payload)
    name.assert_called_once_with(payload)
    task = client.create_task.call_args.kwargs["request"]["task"]
    assert task["name"].endswith("/tasks/s-poll-2-r1")
    assert task["http_request"]["url"] == "https://worker.example/tasks/transcribe"
    assert task["http_request"]["oidc_token"]["audience"] == "https://worker.example"
    assert events == [("task_deduplicated", {
        "session_id": "s", "step": "transcribe", "request_id": "req",
    })]


def test_http_client_is_created_only_on_first_delivery(monkeypatch):
    from google.cloud import tasks_v2

    client = MagicMock()
    factory = MagicMock(return_value=client)
    monkeypatch.setattr(tasks_v2, "CloudTasksClient", factory)
    queue = http_queue()
    factory.assert_not_called()
    queue.enqueue(HttpTask("one", "/tasks/cell", b"{}"))
    queue.enqueue(HttpTask("two", "/tasks/cell", b"{}"))
    factory.assert_called_once_with()


def test_every_transport_is_queued_through_the_same_call():
    """A caller holds a `Queue[T]` and calls `enqueue(payload, delay_s)` whatever delivers it."""
    client = MagicMock()
    client.queue_path.return_value = "projects/p/locations/r/queues/q"
    task = HttpTask("cell-1", "/tasks/cell", b"{}")
    in_process = InProcessQueue[HttpTask](task_name_fn=lambda t: t.name)
    queues: list[Queue[HttpTask]] = [in_process, http_queue(client)]
    for queue in queues:
        queue.enqueue(task, delay_s=15)
    assert in_process.pending == [task]
    assert client.create_task.call_args.kwargs["request"]["task"]["name"].endswith("/tasks/cell-1")


def test_in_process_queue_accepts_ownerless_payloads_and_bounds_retries():
    delivered = []

    def dispatch(payload, retry):
        delivered.append((payload["cell"], retry))
        return 503

    queue = InProcessQueue(dispatch, task_name_fn=lambda payload: payload["cell"])
    queue.enqueue({"cell": "one"})
    queue.enqueue({"cell": "one"})
    queue.enqueue({"cell": "two"})
    queue.drain()
    assert delivered == [("one", 0), ("one", 1), ("two", 0), ("two", 1)]


def test_in_process_queue_deduplicates_by_injected_product_name():
    queue = InProcessQueue(task_name_fn=task_name)
    payload = TaskPayload(kind="validate", uid="u", sid="s")
    queue.enqueue(payload)
    queue.enqueue(payload)
    assert queue.pending == [payload]
    assert queue.seen == {"s-validate"}
