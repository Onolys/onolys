"""Eval task payloads over the API's shared delivery implementations."""

import json
from typing import Any, Literal
from uuid import uuid4

from onolys_api.external.cloud_tasks.queue import HttpTask, HttpTaskQueue, InProcessQueue, Queue
from pydantic import BaseModel, Field

from onolys_eval_backend.constants import TASK_DEADLINE_S


class EvalTask(BaseModel):
    """Work item shared by local and cloud delivery, with an ID used for deduplication."""
    kind: Literal["cell", "tick", "delete", "transcribe", "sweep", "prepare"]
    payload: dict[str, Any]
    task_id: str = Field(default_factory=lambda: uuid4().hex)


def _http_task(task: EvalTask) -> HttpTask:
    """Build a JSON request to the worker endpoint for the task's kind."""
    body = json.dumps(task.payload, allow_nan=False).encode()
    return HttpTask(task.task_id, f"/tasks/{task.kind}", body, TASK_DEADLINE_S)


class TaskQueue:
    """Keep eval task identity while delegating transport, deduplication and retries."""

    def __init__(self, config, *, client=None, dispatcher=None):
        self._dispatcher = dispatcher
        self.transport: Queue[EvalTask]
        if config.is_local:
            self.transport = InProcessQueue[EvalTask](
                self._dispatch, auto=config.environment == "local",
                task_name_fn=lambda task: task.task_id,
            )
        else:
            self.transport = HttpTaskQueue[EvalTask](
                project=config.project, region=config.region, queue=config.tasks_queue,
                worker_url=config.worker_url, invoker_email=config.tasks_sa,
                audience=config.task_audience, to_task=_http_task, client=client,
            )

    def _dispatch(self, task, retry):
        """Pass the task and retry count to the bound local handler."""
        if self._dispatcher is None:
            raise RuntimeError("no dispatcher bound")
        return self._dispatcher(task, retry)

    def bind(self, dispatcher):
        """Deliver local tasks through `dispatcher`; the cloud transport never calls it."""
        self._dispatcher = dispatcher

    def enqueue(self, kind, payload, *, delay_seconds=0, task_id=None):
        """Schedule immediate or delayed delivery, reusing the supplied task ID when provided."""
        task = EvalTask(kind=kind, payload=payload, **({"task_id": task_id} if task_id else {}))
        self.transport.enqueue(task, delay_seconds)
