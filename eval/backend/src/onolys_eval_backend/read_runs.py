"""Authenticated history, unit outputs, and reruns from saved snapshots."""

import hmac
import logging

from fastapi import APIRouter, Request
from onolys_api.utils.error_codes import ErrorCode

from onolys_eval_backend import eval_view
from onolys_eval_backend.access import owned_by, require_run, valid_record_id
from onolys_eval_backend.constants import task_of_engine
from onolys_eval_backend.errors import error, stored_error_code
from onolys_eval_backend.eval_group import delete_failed
from onolys_eval_backend.logs import emit
from onolys_eval_backend.runs.create import rerun_saved
from onolys_eval_backend.runs.responses import (
    ModelKindMismatch,
    RerunRequest,
    RerunResult,
    RunDetail,
    RunHistory,
    SavedInputUnavailable,
)
from onolys_eval_backend.scheduler.recovery import ensure_tick

router = APIRouter()
logger = logging.getLogger(__name__)
SUMMARY_FIELDS = (
    "name",
    "description",
    "status",
    "created_at",
    "cancel_requested",
    "cancelled_at",
    "input",
    "launch_id",
    "engine",
    "combo",
    "combo_key",
    "session_set_hash",
    "session_count",
    "repeats",
    "change_goal",
    "language",
    "coded_span",
    "total_units",
    "completed_units",
    "done_units",
    "failed_units",
    "cancelled_units",
    "usage",
    "cost_usd_est",
    "unpriced_units",
    "protocol_version",
    "engine_version",
    "engine_git_sha",
    "eval_git_sha",
)


def run_summary(rid, run, uid, creator_key_secret: bytes):
    """Allowlist the public saved fields so storage paths never become API fields."""
    out = {"run_id": rid, **{key: run.get(key) for key in SUMMARY_FIELDS}}
    out["task"] = task_of_engine(run["engine"])  # engine is the single source of the run kind
    out["can_manage"] = owned_by(run, uid)
    creator = (run.get("created_by") or "").strip().lower()
    out["created_by"] = creator.partition("@")[0] or None
    out["creator_key"] = (
        hmac.digest(creator_key_secret, f"eval-run-creator:{creator}".encode(), "sha256")
        .hex()[:32] if creator else None
    )
    code = stored_error_code(run.get("error_code"))
    out["error_code"] = code.code if code else None
    delete_code = stored_error_code(run.get("delete_error")) if delete_failed(run) else None
    out["delete_error"] = delete_code.code if delete_code else None
    return out


@router.get("/v1/runs", response_model=RunHistory)
def history(request: Request):
    """List all saved runs, newest first, for an allowlisted caller."""
    repository = request.app.state.services.repository
    uid = request.state.user_uid
    secret = request.app.state.config.uid_hmac_key.get_secret_value().encode()
    runs = repository.list_runs((
        *SUMMARY_FIELDS, "created_by", "owner_uid", "error_code",
        "delete_n", "delete_limit", "delete_error",
    ))
    return {"runs": [run_summary(rid, run, uid, secret) for rid, run in runs.items()]}


@router.get("/v1/runs/{run_id}", response_model=RunDetail)
def run_detail(request: Request, run_id: str):
    """Get a saved run with live unit statuses and progress counts."""
    services = request.app.state.services
    uid = request.state.user_uid
    run = require_run(services.repository, run_id, uid)
    secret = request.app.state.config.uid_hmac_key.get_secret_value().encode()
    summary = run_summary(run_id, run, uid, secret)
    if summary["status"] == "deleting":
        return {**summary, "units": [], "running_units": 0, "queued_units": 0}
    if summary["can_manage"]:
        try:  # Safety net for the owner's stalled tick chain.
            ensure_tick(services, run_id, run)
        except Exception as exc:
            emit(
                logger, "tick_reenqueue_failed", logging.ERROR,
                eval_run_id=run_id, exc=exc,
            )
    units = [] if run.get("preparation_id") else eval_view.build_units(services, run)
    # Outputs are fetched through /units/{id}/output; compare has dedicated read routes.
    counts = eval_view.live_counts(units)
    if summary["status"] == "queued" and counts["running_units"]:
        summary["status"] = "running"  # the scheduler has not ticked yet; never show "queued"
    return {
        **summary,
        **counts,
        "units": units,
    }


@router.get("/v1/runs/{run_id}/units/{unit_id}/output", response_model=dict[str, object])
def unit_output(request: Request, run_id: str, unit_id: str):
    """Get the stored output for a unit belonging to the requested run."""
    services = request.app.state.services
    run = require_run(services.repository, run_id, request.state.user_uid)
    # Only units of this eval run resolve: a run id from another group, or any path, is a 404.
    output = eval_view.output_for(services, run, unit_id) if valid_record_id(unit_id) else None
    if not isinstance(output, dict):
        error(ErrorCode.NOT_FOUND, detail=f"unit id did not match a saved output in run {run_id}")
    return output


@router.post("/v1/runs/{run_id}/rerun", response_model=RerunResult)
def rerun(request: Request, run_id: str, body: RerunRequest | None = None):
    """Start a fresh run using the saved model route and original inputs."""
    services = request.app.state.services
    saved = require_run(services.repository, run_id, request.state.user_uid, write=True)
    try:
        return rerun_saved(
            services, request.app.state.config, saved, body,
            request.state.user_email, request.state.user_uid,
        )
    except ModelKindMismatch as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"rerun of run {run_id}: model kind does not match the evaluation",
            exc=exc,
        )
    except SavedInputUnavailable as exc:
        error(
            ErrorCode.INVALID_STATE,
            detail=f"rerun of run {run_id}: saved input no longer matches an available session",
            exc=exc,
        )
    except (ValueError, KeyError) as exc:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"rerun of run {run_id}: saved configuration invalid",
            exc=exc,
        )
    except Exception as exc:
        error(
            ErrorCode.UPSTREAM_UNAVAILABLE,
            detail=f"rerun of run {run_id} failed", exc=exc,
        )
