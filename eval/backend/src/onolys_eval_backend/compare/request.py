"""Shared request-side loading for the report and compare routes."""
from fastapi import Request
from onolys_api.utils.error_codes import ErrorCode
from onolys_eval.summary.source import SourceNotFound

from onolys_eval_backend.compare.data import load_compare_data, load_projection
from onolys_eval_backend.compare.detection import load_detection_data
from onolys_eval_backend.compare.errors import CompareError
from onolys_eval_backend.compare.loader import CompareLoader, validate_run_ids
from onolys_eval_backend.compare.source import ServiceEvalRunSource
from onolys_eval_backend.constants import DETECTION_TASK, MAX_COMPARE_RUNS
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
        tasks = source.authorize_runs(run_ids)
    except CompareError as exc:
        error(exc.code, detail=exc.detail, exc=exc)
    except SourceNotFound as exc:
        error(
            ErrorCode.NOT_FOUND,
            detail=f"at least one of the {len(run_ids)} selected runs is absent or inaccessible",
            exc=exc,
        )
    if len(tasks) != 1:  # detection and coding runs never share a comparison
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"runs {sorted(run_ids)} mix run kinds: {sorted(tasks)}",
        )
    loader = CompareLoader(source, services.prices, request.app.state.compare_cache)
    return loader, run_ids, tasks.pop()


def _coding_selection(request: Request, runs: str):
    """Select coding runs for views that only exist for them (lines, globals, reasoning)."""
    loader, run_ids, task = _selection(request, runs)
    if task == DETECTION_TASK:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"runs {sorted(run_ids)} are detection runs; this view is coding-only",
        )
    return loader, run_ids


def load_report_view(request: Request, runs: str = ""):
    """Prepare the report data of either run kind; errors become HTTP responses."""
    loader, run_ids, task = _selection(request, runs)
    try:
        if task == DETECTION_TASK:
            return load_detection_data(loader, run_ids)
        return load_compare_data(loader, loader.prices, run_ids)
    except CompareError as exc:
        error(exc.code, detail=exc.detail, exc=exc)


def load_view(request: Request, runs: str = ""):
    """Prepare coding metrics for the selected runs; detection runs have no such views."""
    loader, run_ids = _coding_selection(request, runs)
    try:
        return load_compare_data(loader, loader.prices, run_ids)
    except CompareError as exc:
        error(exc.code, detail=exc.detail, exc=exc)


def load_saved_view(request: Request, runs: str = ""):
    """Load saved repeat projections, including reports without computable metrics."""
    loader, run_ids = _coding_selection(request, runs)
    try:
        return loader, load_projection(loader, run_ids), run_ids
    except CompareError as exc:
        error(exc.code, detail=exc.detail, exc=exc)
