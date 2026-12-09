"""Shared request-side loading for the report and compare routes."""
from fastapi import HTTPException, Request
from onolys_api.utils.error_codes import ErrorCode
from onolys_eval.summary.source import SourceNotFound

from onolys_eval_backend.compare.data import load_compare_data, load_projection
from onolys_eval_backend.compare.errors import CompareError
from onolys_eval_backend.compare.loader import CompareLoader, validate_run_ids
from onolys_eval_backend.compare.source import ServiceEvalRunSource
from onolys_eval_backend.constants import MAX_COMPARE_RUNS


def fail(status, code):
    """Raise an HTTP error with a stable response code and its readable message."""
    raise HTTPException(status, {"code": code, "message": code.replace("_", " ")})


def _selection(request: Request, runs: str):
    """Validate the run query and authorize every selection before reading any outputs."""
    if "combos" in request.query_params:
        fail(422, "invalid_combos")
    if len(request.query_params.getlist("runs")) > 1:
        fail(422, "invalid_runs")
    services = request.app.state.services
    run_ids = runs.split(",", MAX_COMPARE_RUNS)
    source = ServiceEvalRunSource(services, request.state.user_uid)
    try:
        validate_run_ids(run_ids)
        source.authorize_runs(run_ids)
    except CompareError as error:
        fail(error.status, error.code)
    except SourceNotFound:
        fail(404, ErrorCode.NOT_FOUND.code)
    return CompareLoader(source, services.prices, request.app.state.compare_cache), run_ids


def load_view(request: Request, runs: str = ""):
    """Prepare metrics for the selected runs and surface input errors as HTTP responses."""
    loader, run_ids = _selection(request, runs)
    try:
        return load_compare_data(loader, loader.prices, run_ids)
    except CompareError as e:
        fail(e.status, e.code)


def load_saved_view(request: Request, runs: str = ""):
    """Load saved repeat projections, including reports without computable metrics."""
    loader, run_ids = _selection(request, runs)
    try:
        return loader, load_projection(loader, run_ids), run_ids
    except CompareError as e:
        fail(e.status, e.code)
