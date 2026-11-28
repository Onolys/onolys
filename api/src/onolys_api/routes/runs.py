"""Runs and reports.

`POST /sessions/{id}/runs` starts a run by hand: the first run when auto-start was held back by
the cap (same transcript, stored final rating, current speaker choice). A failed session is not
re-run here: `POST /sessions/{id}/retry` is the one capped retry path, and
re-enters the run through the pipeline start feature. A rating is final once its report is ready:
409 `rating_final`. It reserves a cap slot (429 `daily_cap_reached`), creates the run, moves the
session to `running` (clears the cap error) and enqueues the `run` task; the worker does the rest.
`preset` changes LLM routes only: the transcript and its STT are reused.
"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Request, Response
from pydantic import BaseModel, Field

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.data.models import (
    OutputValidation,
    RunDoc,
    SessionDoc,
    SttInfo,
)
from onolys_api.errors import ErrorResponse
from onolys_api.pipeline.start import RunRequest, RunStarted, create_run
from onolys_api.repo.base import NotFoundError
from onolys_api.routes.ids import ResourceId

ERRORS = {"default": {"model": ErrorResponse, "description": "Error"}}
router = APIRouter(prefix="/sessions/{id}", tags=["runs"], responses=ERRORS)
runs_router = APIRouter(tags=["runs"], responses=ERRORS)
User = Annotated[AuthUser, Depends(current_user)]


class RunView(BaseModel):
    run_id: str
    session_id: str
    status: str
    stage: str | None = None
    n_runs: int
    preset: str | None = None
    stt: SttInfo | None = None
    rating_id: str | None = None
    code_version: str
    attempts: int
    started: datetime | None = None
    ended: datetime | None = None
    error: str | None = None
    run_info: dict[str, Any] | None = None
    validation: OutputValidation | None = None


class RunList(BaseModel):
    items: list[RunView]


MAX_REPORT_VERSION = 1_000_000  # far past any real count; keeps the query clear of int64 overflow


class ReportListItem(BaseModel):
    version: int
    report_id: str
    run_id: str
    created_at: datetime


class ReportList(BaseModel):
    items: list[ReportListItem]


class ReportView(ReportListItem):
    report_schema_version: str
    report: dict[str, Any] = Field(description="The typed report JSON, stored verbatim")


def _view(r: RunDoc) -> RunView:
    return RunView(
        run_id=r.run_id, session_id=r.session_id, status=r.status, stage=r.stage,
        n_runs=r.n_runs, preset=r.preset, stt=r.stt, rating_id=r.rating_id,
        code_version=r.code_version, attempts=r.attempts, started=r.started, ended=r.ended,
        error=r.error, run_info=r.run_info, validation=r.validation,
    )  # fmt: skip


def _open(repo, uid: str, id: str) -> SessionDoc:
    s = repo.get_session(uid, id)
    if s.state == "deleting":
        raise NotFoundError()
    return s


def _open_session(request: Request, user: AuthUser, id: str) -> SessionDoc:
    return _open(request.app.state.repo, user.uid, id)


@router.post(
    "/runs",
    operation_id="startRun",
    status_code=202,
    response_model=RunStarted,
    summary="Start the first run by hand (held back by the cap)",
    description=(
        "Needs the transcript and the confirmed speaker; uses the stored final rating revision "
        "or runs as no-rating. `preset` changes LLM routes only (the transcript is reused). "
        "Counts against the daily cap: 429 `daily_cap_reached`; 429 `concurrent_runs` while "
        "another run is in progress. 409 `rating_final` once a report exists (the rating is "
        "final: no re-run, interview sessions included). 409 `invalid_state` while a run "
        "is in progress, before the inputs exist, or on a failed session (use "
        "`POST /sessions/{id}/retry`)."
    ),
)
def start_run(
    id: ResourceId, request: Request, user: User, body: RunRequest | None = None
) -> RunStarted:
    return create_run(
        request.app.state.repo, getattr(request.app.state, "queue", None),
        request.app.state.settings, request.app.state.presets, user.uid, id, body or RunRequest(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get(
    "/runs",
    operation_id="listRuns",
    response_model=RunList,
    summary="The session's runs, oldest first",
)
def list_runs(id: ResourceId, request: Request, user: User) -> RunList:
    _open_session(request, user, id)
    return RunList(items=[_view(r) for r in request.app.state.repo.list_runs(user.uid, id)])


@runs_router.get(
    "/runs/{run_id}",
    operation_id="getRun",
    response_model=RunView,
    summary="One run: status, params, run_info",
)
def get_run(run_id: ResourceId, request: Request, user: User) -> RunView:
    repo = request.app.state.repo
    run = repo.get_run_by_id(user.uid, run_id)
    _open_session(request, user, run.session_id)
    return _view(run)


@router.get(
    "/reports",
    operation_id="listReports",
    response_model=ReportList,
    summary="Report versions, oldest first",
)
def list_reports(id: ResourceId, request: Request, user: User) -> ReportList:
    _open_session(request, user, id)
    docs = request.app.state.repo.list_reports(user.uid, id)
    return ReportList(
        items=[
            ReportListItem(version=d.version, report_id=d.id, run_id=d.run_id,
                           created_at=d.created_at)
            for d in docs
        ]
    )  # fmt: skip


@router.get(
    "/reports/{version}",
    operation_id="getReport",
    response_model=ReportView,
    summary="One report by integer version (the public report address)",
    description="`Cache-Control: private, no-store`: the report carries PHI.",
)
def get_report(
    id: ResourceId,
    version: Annotated[int, Path(ge=1, le=MAX_REPORT_VERSION)],
    request: Request,
    response: Response,
    user: User,
):
    _open_session(request, user, id)
    d = request.app.state.repo.get_report_by_version(user.uid, id, version)
    response.headers["Cache-Control"] = "private, no-store"
    assert d.report is not None
    return ReportView(
        version=d.version, report_id=d.id, run_id=d.run_id, created_at=d.created_at,
        report_schema_version=d.report_schema_version, report=d.report,
    )  # fmt: skip
