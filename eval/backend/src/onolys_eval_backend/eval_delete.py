"""Delete only one eval group's native cells and output blobs, then its group doc."""

import hashlib
import hmac
import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend.access import valid_record_id
from onolys_eval_backend.constants import DELETE_RETRY_DELAY_S, TASK_DEADLINE_S
from onolys_eval_backend.errors import error, integer_label
from onolys_eval_backend.eval_group import delete_attempt, delete_limit, pending_delete_attempt
from onolys_eval_backend.logs import emit
from onolys_eval_backend.runs.responses import DeleteRequest, SavedRun
from onolys_eval_backend.scheduler.plan import provider_of
from onolys_eval_backend.scheduler.recovery import parse_stamp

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
    for cell in repository.list_cell_artifacts(doc["eval_run_id"]):
        # Keep the cell available for retries until its slot is released.
        repository.release_slot(provider, cell.id)
        repository.delete_cell(cell)


def _enqueue_delete(services, run_id: str, n: int, *, delay=0, suffix="") -> None:
    """Schedule an attempt with a stable task name for the delivery path."""
    services.queue.enqueue(
        "delete", {"eval_run_id": run_id, "n": n}, delay_seconds=delay,
        task_id=f"{run_id}-delete-{n}{suffix}",
    )


def run_delete(services, eval_run_id: str, n: int) -> str:
    """Delete once under a durable lease, retrying failures within the current budget."""
    repository = services.repository
    now = datetime.now(UTC)
    until = now + timedelta(seconds=TASK_DEADLINE_S)
    doc = repository.claim_delete(eval_run_id, n, now.isoformat(), until.isoformat())
    if doc is None:
        return "noop"
    try:
        _delete_all(services, doc)
        if not repository.finish_delete(eval_run_id, n, datetime.now(UTC).isoformat()):
            return "noop"
    except Exception as exc:
        code = ErrorCode.INTERNAL_ERROR
        emit(
            logger, "eval_run_delete_failed", logging.ERROR,
            exc=exc, eval_run_id=eval_run_id, n=n, error_code=code,
        )
        if not repository.finish_delete(eval_run_id, n, datetime.now(UTC).isoformat(), code.code):
            return "noop"
        if n < delete_limit(doc):
            _enqueue_delete(services, eval_run_id, n + 1, delay=DELETE_RETRY_DELAY_S)
        return "failed"
    emit(logger, "eval_run_deleted", eval_run_id=eval_run_id)
    return "deleted"


def recover_delete(services, run_id: str, doc: dict, now: datetime) -> None:
    """Repair stalled delivery and record a final failure when its worker lease expires."""
    at, lease = now.isoformat(), doc.get("delete_lease_until")
    if lease and lease <= at and delete_attempt(doc) >= delete_limit(doc):
        services.repository.finish_delete(
            run_id, delete_attempt(doc), at, ErrorCode.INTERNAL_ERROR.code, expired_only=True,
        )
        return
    n = pending_delete_attempt(doc, at)
    updated = parse_stamp(doc.get("delete_updated_at"))
    stale = updated is None or (now - updated).total_seconds() >= DELETE_RETRY_DELAY_S
    if n is not None and stale:
        # A stuck delivery's original task name may already be consumed by the queue.
        epoch = int(now.timestamp() // DELETE_RETRY_DELAY_S)
        _enqueue_delete(services, run_id, n, suffix=f"-recover-{epoch}")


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
    if not valid_record_id(run_id):
        error(ErrorCode.NOT_FOUND, detail="delete request has an invalid run id")
    status, n = repository.request_delete(
        run_id, request.state.user_uid, datetime.now(UTC).isoformat(),
    )
    if status is None:
        error(ErrorCode.NOT_FOUND, detail=f"run {run_id} is absent or unavailable to the caller")
    if status != "deleting":
        error(
            ErrorCode.INVALID_STATE,
            detail=f"run {run_id} is {status}; only a finished run can be deleted",
        )
    if n is not None:
        try:
            _enqueue_delete(services, run_id, n)
        except Exception as exc:
            error(
                ErrorCode.UPSTREAM_UNAVAILABLE, detail=f"could not enqueue deletion for {run_id}",
                exc=exc,
            )
        emit(
            logger,
            "eval_run_delete_requested",
            eval_run_id=run_id,
            email_hash=_email_hash(services, request.state.user_email),
        )
    return {"run_id": run_id, "status": "deleting"}


def dispatch_delete(services, body: dict):
    """Validate the queued run and attempt identifiers before processing deletion."""
    eval_run_id, n = body.get("eval_run_id"), body.get("n")
    if not isinstance(eval_run_id, str) or not eval_run_id or type(n) is not int or n < 1:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"eval_run_id is {type(eval_run_id).__name__}, n is {integer_label(n)}; a non-empty eval_run_id and an attempt number of at least 1 are required",  # noqa: E501
        )
    run_delete(services, eval_run_id, n)
    return {"status": "ok"}


@router.post("/tasks/delete")
def delete_task(request: Request, body: dict):
    """Process a queued deletion attempt for a run already marked for removal."""
    return dispatch_delete(request.app.state.services, body)
