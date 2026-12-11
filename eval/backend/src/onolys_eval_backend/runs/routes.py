"""Eval run routes: create and cancel."""

import logging
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from onolys_api.external.gcs.blobs import BlobNotFoundError
from onolys_api.utils.error_codes import ErrorCode
from onolys_engine import InputError, InvalidCodedSpan, SessionTooLong

from onolys_eval_backend.access import require_run
from onolys_eval_backend.constants import MAX_UNITS
from onolys_eval_backend.errors import error
from onolys_eval_backend.eval_sessions import (
    SessionImportError,
)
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
    except SelectionError as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail="run creation rejected: invalid model selection",
            exc=exc,
        )
    except RunTooLarge as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"run creation rejected: {exc.count} units exceed the limit of {MAX_UNITS}",
            exc=exc,
        )
    except ModelKindMismatch as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail="run creation rejected: model kind does not match the evaluation",
            exc=exc,
        )
    except RunInputError as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail="run creation rejected: invalid coding settings", exc=exc,
        )
    except SessionImportError as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail="run creation rejected: session import failed", exc=exc,
        )
    except DuplicateRuns as exc:
        error(
            ErrorCode.CONFLICT,
            detail=f"{len(exc.matches)} existing runs match the requested settings",
            matches=exc.matches,
        )
    except (ValueError, BlobNotFoundError, InputError, InvalidCodedSpan, SessionTooLong) as exc:
        kind = "an input is absent" if isinstance(exc, BlobNotFoundError) else "invalid input"
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"run creation rejected: {kind}", exc=exc,
        )
    except Exception as exc:
        error(
            ErrorCode.UPSTREAM_UNAVAILABLE,
            detail="run creation failed", exc=exc,
        )


@router.post("/v1/runs/{run_id}/cancel", response_model=CancelResult)
def cancel_run(request: Request, run_id: str):
    """Set this run's cancellation flag so the tick can cancel unstarted cells.

    Claimed cells can finish. Repeating the request preserves the original cancellation time.
    """
    repository = request.app.state.services.repository
    require_run(repository, run_id, request.state.user_uid, write=True)
    cancelled = repository.cancel_run(run_id, at=datetime.now(UTC).isoformat())
    run = repository.get_run(run_id) if cancelled else None
    if run is None:
        error(ErrorCode.NOT_FOUND, detail=f"run {run_id} disappeared before it could be cancelled")
    return {"run_id": run_id, "status": run["status"], "cancelled_at": run.get("cancelled_at")}
