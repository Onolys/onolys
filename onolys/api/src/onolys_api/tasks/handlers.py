"""Task kinds and their execution policy, bound to feature handlers by the app."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from onolys_api.utils.constants import (
    SESSION_DETECTING,
    SESSION_RUNNING,
    SESSION_TRANSCRIBING,
    TASK_DELETE,
    TASK_DETECT_CLINICIAN,
    TASK_FAILURE_STT,
    TASK_INTERVIEW_SWEEP,
    TASK_RESET_EMAIL,
    TASK_RUN,
    TASK_TRANSCRIBE,
    TASK_VALIDATE,
    SessionState,
    TaskFailureStage,
    TaskKind,
)

if TYPE_CHECKING:
    from onolys_api.external.cloud_tasks.queue import TaskPayload
    from onolys_api.tasks.runner import TaskContext


Handler = Callable[["TaskContext"], None]


def _step_name(payload: TaskPayload, label: str | None = None) -> str:
    """Key the delivery by session and step."""
    return f"{payload.sid}-{label or payload.kind}"


def _transcription_name(payload: TaskPayload) -> str:
    """Use the payload's key as the step label for polls and recovery deliveries."""
    return _step_name(payload, payload.key)


def _numbered_name(payload: TaskPayload) -> str:
    """Give a later sweep or deletion its own deduplication key when a number is supplied."""
    if payload.n:
        return f"{payload.sid}-{payload.kind}-{payload.n}"
    return _step_name(payload)


def _run_name(payload: TaskPayload) -> str:
    """Use the required run ID to distinguish separate coding runs for one session."""
    if not payload.run_id:
        raise ValueError("run task needs run_id")
    return f"{payload.run_id}-{payload.kind}"


def _reset_name(payload: TaskPayload) -> str:
    """Deduplicate password reset emails by opaque request key without embedding the address."""
    if not payload.key:
        raise ValueError("reset-email task needs key")
    return f"reset-{payload.key}"


@dataclass(frozen=True)
class HandlerSpec:
    """Shares each task kind's naming, claim and failure policy between enqueuing and execution."""
    step: str | None = None  # step record name; also the session step label
    scope: Literal["step", "run"] = "step"
    claim: bool = True  # False: a task that guards itself or needs no session/run claim
    complete_claim: bool = True  # The run handler completes atomically with its report.
    failure_stage: TaskFailureStage = TASK_RUN
    name: Callable[[TaskPayload], str] = _step_name
    failure_state: SessionState | None = None  # only this session state can fail this step
    resume_state: SessionState | None = None  # retry dispatch after a committed transition

    def bind(self, fn: Handler) -> TaskHandler:
        """Pair a feature callback with the policy the delivery runner will apply to it."""
        return TaskHandler(fn, self)


@dataclass(frozen=True)
class TaskHandler:
    """Bundles a feature callback and its queue policy for one task kind."""
    fn: Handler
    spec: HandlerSpec


HANDLER_SPECS: dict[TaskKind, HandlerSpec] = {
    TASK_VALIDATE: HandlerSpec(step=TASK_VALIDATE),
    TASK_TRANSCRIBE: HandlerSpec(
        step=TASK_TRANSCRIBE, claim=False, failure_stage=TASK_FAILURE_STT,
        name=_transcription_name, failure_state=SESSION_TRANSCRIBING,
    ),
    TASK_DETECT_CLINICIAN: HandlerSpec(
        step=TASK_DETECT_CLINICIAN, failure_state=SESSION_DETECTING, resume_state=SESSION_RUNNING,
    ),
    TASK_RUN: HandlerSpec(scope="run", complete_claim=False, name=_run_name),
    TASK_DELETE: HandlerSpec(claim=False, name=_numbered_name),
    TASK_INTERVIEW_SWEEP: HandlerSpec(claim=False, name=_numbered_name),
    TASK_RESET_EMAIL: HandlerSpec(claim=False, name=_reset_name),
}


def task_name(payload: TaskPayload) -> str:
    """Name product tasks for idempotent enqueue.

    Task names make enqueue idempotent inside Cloud Tasks' dedup window: `{sid}-validate`,
    `{sid}-transcribe`, `{sid}-poll-{n}`, `{sid}-recover-{owner}` (the last two are
    `transcribe` tasks named by their `key`), `{sid}-detect-clinician`, `{run_id}-run`,
    `{sid}-delete[-{epoch_s}]`, `{sid}-interview-sweep[-{n}]` (`sid` holds the interview id there),
    `reset-{key}` (password reset: the opaque request key never carries the address).
    """
    return HANDLER_SPECS[payload.kind].name(payload)


def task_handlers(
    *,
    validate: Handler,
    transcribe: Handler,
    detect_clinician: Handler,
    run: Handler,
    delete: Handler,
    interview_sweep: Handler,
    reset_email: Handler,
) -> dict[TaskKind, TaskHandler]:
    """Bind the feature functions to the policies shared with the queue."""
    functions = {
        TASK_VALIDATE: validate,
        TASK_TRANSCRIBE: transcribe,
        TASK_DETECT_CLINICIAN: detect_clinician,
        TASK_RUN: run,
        TASK_DELETE: delete,
        TASK_INTERVIEW_SWEEP: interview_sweep,
        TASK_RESET_EMAIL: reset_email,
    }
    return {kind: spec.bind(functions[kind]) for kind, spec in HANDLER_SPECS.items()}
