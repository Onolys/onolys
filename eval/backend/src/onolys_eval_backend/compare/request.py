"""Shared request-side loading for the report and compare routes."""
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from onolys_api.utils.error_codes import ErrorCode
from onolys_eval.summary.source import SourceNotFound

from onolys_eval_backend.compare.data import load_compare_data, load_projection, read_selected
from onolys_eval_backend.compare.detection import load_detection_data
from onolys_eval_backend.compare.errors import CompareError
from onolys_eval_backend.compare.loader import CompareLoader, validate_run_ids
from onolys_eval_backend.compare.source import ServiceEvalRunSource
from onolys_eval_backend.constants import DETECTION_TASK, MAX_COMPARE_RUNS, RunTask, task_of_engine
from onolys_eval_backend.errors import error


@dataclass(frozen=True)
class ComparisonSelection:
    """Authorized runs and their kind, before any result is read."""
    loader: CompareLoader
    run_ids: list[str]
    engines: set[str]
    task: RunTask


def select_runs(request: Request, runs: str = "") -> ComparisonSelection:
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
    source = ServiceEvalRunSource(services)
    try:
        validate_run_ids(run_ids)
        engines = source.load_run_engines(run_ids)
    except CompareError as exc:
        error(exc.code, detail=exc.detail, exc=exc)
    except SourceNotFound as exc:
        error(
            ErrorCode.NOT_FOUND,
            detail=f"at least one of the {len(run_ids)} selected runs does not exist",
            exc=exc,
        )
    tasks = {task_of_engine(engine) for engine in engines}
    if len(tasks) != 1:
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"runs {sorted(run_ids)} mix run kinds: {sorted(tasks)}",
        )
    loader = CompareLoader(source, services.prices, request.app.state.compare_cache)
    return ComparisonSelection(loader, run_ids, engines, tasks.pop())


SelectedRuns = Annotated[ComparisonSelection, Depends(select_runs)]


def load_selected(selection: ComparisonSelection, *, coding_only=False, saved_only=False,
                  inputs_only=False):
    """Load the selected results under the view's policy and map compare failures."""
    loader, run_ids = selection.loader, selection.run_ids
    if selection.task == DETECTION_TASK and (coding_only or saved_only):
        error(
            ErrorCode.INVALID_PARAMETERS,
            detail=f"runs {sorted(run_ids)} are detection runs; this view is coding-only",
        )
    try:
        if inputs_only:
            return read_selected(run_ids, lambda: loader.match(run_ids))
        if saved_only:
            return loader, load_projection(loader, run_ids), run_ids
        if selection.task == DETECTION_TASK:
            return load_detection_data(loader, run_ids)
        return load_compare_data(loader, loader.prices, run_ids)
    except CompareError as exc:
        error(exc.code, detail=exc.detail, exc=exc)
