"""Shared request-side loading for the report and compare routes."""
from fastapi import Request
from onolys_api.utils.error_codes import ErrorCode
from onolys_eval.summary.source import SourceNotFound

from onolys_eval_backend.compare.data import load_compare_data, load_projection
from onolys_eval_backend.compare.errors import CompareError
from onolys_eval_backend.compare.loader import CompareLoader, validate_run_ids
from onolys_eval_backend.compare.source import ServiceEvalRunSource
from onolys_eval_backend.constants import MAX_COMPARE_RUNS
from onolys_eval_backend.errors import error


def _selection(request: Request, runs: str):
    """Validate the run query and authorize every selection before reading any outputs."""
    if "combos" in request.query_params:
        error(ErrorCode.INVALID_PARAMETERS, detail="the combos query parameter is not supported")
    if len(request.query_params.getlist("runs")) > 1:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"runs given {len(request.query_params.getlist('runs'))} times; give it once",
        )
    services = request.app.state.services
    run_ids = runs.split(",", MAX_COMPARE_RUNS)
    source = ServiceEvalRunSource(services, request.state.user_uid)
    try:
        validate_run_ids(run_ids)
        source.authorize_runs(run_ids)
    except CompareError as exc:
        error(exc.code, detail=exc.detail, exc=exc)
    except SourceNotFound as exc:
        error(
            ErrorCode.NOT_FOUND,
            detail=f"at least one of the {len(run_ids)} selected runs is absent or inaccessible",
            exc=exc,
        )
    return CompareLoader(source, services.prices, request.app.state.compare_cache), run_ids


def load_view(request: Request, runs: str = ""):
    """Prepare metrics for the selected runs and surface input errors as HTTP responses."""
    loader, run_ids = _selection(request, runs)
    try:
        return load_compare_data(loader, loader.prices, run_ids)
    except CompareError as exc:
        error(exc.code, detail=exc.detail, exc=exc)


def load_saved_view(request: Request, runs: str = ""):
    """Load saved repeat projections, including reports without computable metrics."""
    loader, run_ids = _selection(request, runs)
    try:
        return loader, load_projection(loader, run_ids), run_ids
    except CompareError as exc:
        error(exc.code, detail=exc.detail, exc=exc)
