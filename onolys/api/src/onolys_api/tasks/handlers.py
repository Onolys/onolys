"""Task kinds and their execution policy, bound to feature handlers by the app."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from onolys_api.tasks.runner import TaskContext


Handler = Callable[["TaskContext"], None]


@dataclass(frozen=True)
class HandlerSpec:
    fn: Handler
    step: str | None = None  # step record name; also the session step label
    scope: Literal["step", "run"] = "step"
    claim: bool = True  # False: a task that guards itself or needs no session/run claim
    complete_claim: bool = True  # The run handler completes atomically with its report.


def task_handlers(
    *,
    validate: Handler,
    transcribe: Handler,
    run: Handler,
    delete: Handler,
    interview_sweep: Handler,
    reset_email: Handler,
) -> dict[str, HandlerSpec]:
    """Bind the six feature functions to their claim and completion policies."""
    return {
        "validate": HandlerSpec(validate, step="validate"),
        "transcribe": HandlerSpec(transcribe, step="transcribe", claim=False),
        "run": HandlerSpec(run, scope="run", complete_claim=False),
        "delete": HandlerSpec(delete, claim=False),
        "interview-sweep": HandlerSpec(interview_sweep, claim=False),
        "reset-email": HandlerSpec(reset_email, claim=False),
    }
