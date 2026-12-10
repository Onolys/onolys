"""Delete only one eval group's native cells and output blobs, then its group doc."""

import hashlib
import hmac
import logging

from fastapi import APIRouter, Request
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.access import require_run
from onolys_eval_backend.constants import (
    DELETE_MAX_ATTEMPTS as MAX_ATTEMPTS,
)
from onolys_eval_backend.constants import (
    DELETE_RETRY_DELAY_S as RETRY_DELAY_S,
)
from onolys_eval_backend.constants import (
    TERMINAL_RUN_STATES,
)
from onolys_eval_backend.errors import error, integer_label
from onolys_eval_backend.logs import emit
from onolys_eval_backend.runs.responses import DeleteRequest, SavedRun
from onolys_eval_backend.scheduler.plan import provider_of

router = APIRouter()
logger = logging.getLogger(__name__)


def _email_hash(services, email: str) -> str:
    """Derive a short keyed identifier so logs can omit the requester's email address."""
    key = services.config.uid_hmac_key.get_secret_value().encode()
    return hmac.new(key, email.encode(), hashlib.sha256).hexdigest()[:16]


def _delete_all(services, doc: dict) -> None:
    """Release provider slots before removing cells so failed releases can be retried."""
    repository = services.repository
    provider = provider_of(doc)
    for cell in repository.list_cells(doc["eval_run_id"]):
        # Keep the cell available for retries until its slot is released.
        repository.release_slot(provider, cell.cell_id)
        repository.delete_cell(cell.cell_id)


def run_delete(services, eval_run_id: str, n: int) -> str:
    """One delete attempt: "deleted", "noop" (nothing to do / not deleting) or "failed"."""
    repository = services.repository
    doc = repository.get_run(eval_run_id)
    if doc is None or doc.get("status") != "deleting":
        return "noop"
    try:
        _delete_all(services, doc)
        repository.delete_run(eval_run_id)  # (4) the group doc, last
    except Exception as exc:
        emit(
            logger, "eval_run_delete_failed", logging.ERROR,
            exc=exc, eval_run_id=eval_run_id, n=n, error_code=ErrorCode.INTERNAL_ERROR,
        )
        repository.update_run(
            eval_run_id, {"delete_error": ErrorCode.INTERNAL_ERROR.code, "delete_n": n},
        )
        if n < MAX_ATTEMPTS:
            services.queue.enqueue(
                "delete", {"eval_run_id": eval_run_id, "n": n + 1}, delay_seconds=RETRY_DELAY_S,
                task_id=f"{eval_run_id}-delete-{n + 1}",
            )
        return "failed"
    emit(logger, "eval_run_deleted", eval_run_id=eval_run_id)
    return "deleted"


@router.post("/v1/runs/{run_id}/delete", status_code=202, response_model=SavedRun)
def delete_run(request: Request, run_id: str, body: DeleteRequest):
    """Queue deletion of a finished run after its ID is confirmed."""
    services = request.app.state.services
    if body.confirm_run_id != run_id:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail="confirm_run_id does not match the run id in the request path",
        )
    repository = services.repository
    doc = require_run(repository, run_id, request.state.user_uid, write=True)
    if doc.get("status") not in TERMINAL_RUN_STATES | {"deleting"}:
        error(
            ErrorCode.INVALID_STATE,
            detail=f"run {run_id} is {doc.get('status')}; only a finished run can be deleted",
        )
    n = int(doc.get("delete_n") or 0) + 1
    repository.update_run(run_id, {"status": "deleting", "delete_n": n, "delete_error": None})
    emit(
        logger,
        "eval_run_delete_requested",
        eval_run_id=run_id,
        email_hash=_email_hash(services, request.state.user_email),
    )
    services.queue.enqueue(
        "delete", {"eval_run_id": run_id, "n": n}, task_id=f"{run_id}-delete-{n}",
    )
    return {"run_id": run_id, "status": "deleting"}


def dispatch_delete(services, body: dict):
    """Validate the queued run and attempt identifiers before processing deletion."""
    eval_run_id, n = body.get("eval_run_id"), body.get("n")
    if not isinstance(eval_run_id, str) or not eval_run_id or not isinstance(n, int) or n < 1:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"eval_run_id is {type(eval_run_id).__name__}, n is {integer_label(n)}; "
            "a non-empty eval_run_id and an attempt number of at least 1 are required",
        )
    run_delete(services, eval_run_id, n)
    return {"status": "ok"}


@router.post("/tasks/delete")
def delete_task(request: Request, body: dict):
    """Process a queued deletion attempt for a run already marked for removal."""
    return dispatch_delete(request.app.state.services, body)
