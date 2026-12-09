"""Trusted task routes and local delivery for ticks and sweeps."""

from fastapi import APIRouter, Request
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.constants import (
    ACTIVE_RUN_STATES as ACTIVE,
)
from onolys_eval_backend.errors import error, integer_label
from onolys_eval_backend.scheduler.recovery import (
    run_sweep,
)
from onolys_eval_backend.scheduler.tick import run_tick

router = APIRouter()


def dispatch_tick(services, body: dict):
    """Validate the delivery and use the current run sequence for recovery tasks."""
    eval_run_id, n = body.get("eval_run_id"), body.get("n")
    if not isinstance(eval_run_id, str) or not eval_run_id or not isinstance(n, int) or n < 1:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"eval_run_id is {type(eval_run_id).__name__}, n is {integer_label(n)}; "
            "a non-empty eval_run_id and a tick number of at least 1 are required",
        )
    if body.get("recover") is True:
        doc = services.repository.get_run(eval_run_id)
        if doc is None or doc.get("status") not in ACTIVE:
            return {"status": "ok"}
        n = doc["tick_seq"]
    run_tick(
        services, eval_run_id, n,
        continuation_key=body.get("resume_key") if body.get("recover") is True else None,
    )  # busy work has queued its own durable recovery timer
    return {"status": "ok"}


def dispatch_sweep(services, body: dict):
    """Validate the continuation cursor and report how many runs the recovery scan visited."""
    cursor = body.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > 4096):
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"sweep cursor is {type(cursor).__name__}"
            + (f" of {len(cursor)} chars (max 4096)" if isinstance(cursor, str) else ""),
        )
    return {"status": "ok", "scanned": run_sweep(services, cursor)}


@router.post("/tasks/tick")
def tick_task(request: Request, body: dict):
    """Process an authenticated scheduling task for a run, including recovery deliveries."""
    return dispatch_tick(request.app.state.services, body)


@router.post("/tasks/sweep")
def sweep_task(request: Request, body: dict | None = None):
    """Scan one page of runs for stalled scheduling or deletion work."""
    return dispatch_sweep(request.app.state.services, body or {})
