"""Eval run routes: create and cancel."""

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from onolys_api.external.gcs.blobs import BlobNotFoundError
from onolys_engine import InputError, InvalidCodedSpan, SessionTooLong

from onolys_eval_backend.access import require_run
from onolys_eval_backend.eval_sessions import (
    SessionImportError,
)
from onolys_eval_backend.logs import log_unavailable
from onolys_eval_backend.matrix import (
    RunTooLarge,
    SelectionError,
)
from onolys_eval_backend.runs.create import create_run
from onolys_eval_backend.runs.responses import (
    CancelResult,
    DuplicateRuns,
    DuplicateRunsResponse,
    LaunchResult,
    ModelKindMismatch,
    RunInputError,
    RunRequest,
)

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post(
    "/v1/runs", response_model=LaunchResult, responses={409: {"model": DuplicateRunsResponse}},
)
def post_run(request: Request, body: RunRequest):
    """Start one run per evaluation and model configuration from the selected input."""
    try:
        launch_id, runs = create_run(
            request.app.state.services,
            request.app.state.config,
            body,
            request.state.user_email,
            request.state.user_uid,
        )
        return {"launch_id": launch_id, "runs": runs}
    except HTTPException:
        raise
    except (SelectionError, RunTooLarge) as error:
        raise HTTPException(422, str(error)) from None
    except ModelKindMismatch as error:
        raise HTTPException(422, error.detail) from None
    except (RunInputError, SessionImportError) as error:
        log_unavailable(logger, "run_create", "invalid", error)
        raise HTTPException(422, str(error)) from None
    except DuplicateRuns as error:
        raise HTTPException(409, {"code": "duplicate_runs", "matches": error.matches}) from None
    except (ValueError, BlobNotFoundError, InputError, InvalidCodedSpan, SessionTooLong) as error:
        absent = isinstance(error, BlobNotFoundError)
        log_unavailable(logger, "run_create", "absent" if absent else "invalid", error)
        raise HTTPException(422, "Invalid run selection or input.") from None
    except Exception as error:
        log_unavailable(logger, "run_create", "infrastructure", error)
        raise HTTPException(503, "Run creation unavailable.") from None


@router.post("/v1/runs/{run_id}/cancel", response_model=CancelResult)
def cancel_run(request: Request, run_id: str):
    """Set this run's cancellation flag so the tick can cancel unstarted cells.

    Claimed cells can finish. Repeating the request preserves the original cancellation time.
    """
    repository = request.app.state.services.repository
    require_run(repository, run_id, request.state.user_uid, write=True)
    if not repository.cancel_run(run_id, at=datetime.now(UTC).isoformat()):
        raise HTTPException(404, "Run not found.")
    run = repository.get_run(run_id)
    return {"run_id": run_id, "status": run["status"], "cancelled_at": run.get("cancelled_at")}
