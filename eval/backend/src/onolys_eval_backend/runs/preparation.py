"""Worker preparation of the saved runs in one launch."""

import logging
from datetime import timedelta
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from onolys_api.external.gcs.blobs import BlobNotFoundError
from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import InputError, InvalidCodedSpan, SessionTooLong
from pydantic import BaseModel, Field

from onolys_eval_backend.constants import DOC_ID_PATTERN, PREPARATION_MAX_ATTEMPTS, TASK_DEADLINE_S
from onolys_eval_backend.errors import error, stored_error_code
from onolys_eval_backend.eval_sessions import SessionImportError, ensure_session, session_set_hash
from onolys_eval_backend.logs import emit
from onolys_eval_backend.runs.create import (
    enqueue_tick,
    pinned_run_fields,
    session_entries,
    validate_goals,
)
from onolys_eval_backend.runs.responses import RunRequest
from onolys_eval_backend.runs.sources import dataset_sources, upload_sources
from onolys_eval_backend.scheduler.recovery import utc_now

router = APIRouter()
logger = logging.getLogger(__name__)


class PreparationTask(BaseModel):
    """Identify the registered launch using its first run ID."""

    launch_id: str = Field(pattern=f"^{DOC_ID_PATTERN}$")


def _prepare_inputs(services, saved):
    """Pin the sources once and return the same inputs for each model combination."""
    prep = saved["preparation"]
    body = RunRequest.model_validate(prep["request"])
    if body.input.dataset_id:
        sources = dataset_sources(services, body)
    else:
        sources = upload_sources(services, body, saved["owner_uid"])
    validate_goals(sources, prep["requires_goal"])
    ids = [ensure_session(services, source) for source in sources]
    by_id = services.repository.get_sessions(ids)
    sessions = [by_id[sid] for sid in ids]
    set_hash, entries = session_set_hash(sessions), session_entries(sessions)
    docs = services.repository.get_runs(prep["run_ids"])
    return {rid: pinned_run_fields(doc, sessions, set_hash, entries) for rid, doc in docs.items()}


def dispatch_preparation(services, body: dict):
    """Prepare a launch under a durable lease and publish the outcome before scheduling cells."""
    launch_id = PreparationTask.model_validate(body).launch_id
    repository = services.repository
    owner, at = uuid4().hex, utc_now()
    saved = repository.claim_preparation(
        launch_id, owner, at.isoformat(), (at + timedelta(seconds=TASK_DEADLINE_S)).isoformat(),
    )
    if saved is None:
        return {"status": "ok"}
    prep = saved["preparation"]
    if prep["attempt"] > PREPARATION_MAX_ATTEMPTS:
        repository.finish_preparation(launch_id, owner, error=ErrorCode.DEADLINE_EXCEEDED)
        return {"status": "ok"}

    updates, code = {}, None
    try:
        updates = _prepare_inputs(services, saved)
    except HTTPException as exc:
        code = stored_error_code(exc.detail.get("code")) if isinstance(exc.detail, dict) else None
        code = code or ErrorCode.INVALID_PARAMETERS
    except (ValueError, BlobNotFoundError, InputError, InvalidCodedSpan, SessionTooLong) as exc:
        if isinstance(exc, SessionImportError):
            code = exc.code
        elif isinstance(exc, InvalidCodedSpan):
            code = ErrorCode.INVALID_CODED_SPAN
        elif isinstance(exc, SessionTooLong):
            code = ErrorCode.SESSION_TOO_LONG
        else:
            code = ErrorCode.INVALID_PARAMETERS
        emit(logger, "preparation_input_failed", logging.WARNING,
             eval_run_id=launch_id, error_code=code, exc=exc)
    except Exception as exc:
        code = ErrorCode.UPSTREAM_UNAVAILABLE
        emit(logger, "preparation_unavailable", logging.ERROR,
             eval_run_id=launch_id, error_code=code, exc=exc)
        if prep["attempt"] < PREPARATION_MAX_ATTEMPTS:
            repository.finish_preparation(launch_id, owner)
            error(code)

    ready = repository.finish_preparation(launch_id, owner, updates=updates, error=code)
    for rid in ready:
        enqueue_tick(services, rid)
    return {"status": "ok"}


@router.post("/tasks/prepare", include_in_schema=False)
def prepare_task(request: Request, body: PreparationTask):
    """Accept a trusted queue delivery for the saved launch."""
    return dispatch_preparation(request.app.state.services, body.model_dump())
