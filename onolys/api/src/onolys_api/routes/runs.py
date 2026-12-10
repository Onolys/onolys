"""Runs and reports (read-only).

The first run starts automatically once the rating and confirmed speaker are in
(`pipeline/start.py`); there is no route to start one by hand.
"""

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Request, Response
from pydantic import BaseModel, Field

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.pipeline.engine import miti_engine
from onolys_api.reports import docs as report_docs
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import OutputValidation, RunDoc
from onolys_api.sessions.lifecycle import owned_open
from onolys_api.sessions.models import SessionDoc, SttInfo
from onolys_api.utils.constants import MAX_REPORT_VERSION
from onolys_api.utils.errors import ERROR_RESPONSES
from onolys_api.utils.ids import ResourceId

router = APIRouter(prefix="/sessions/{id}", tags=["runs"], responses=ERROR_RESPONSES)
runs_router = APIRouter(tags=["runs"], responses=ERROR_RESPONSES)
User = Annotated[AuthUser, Depends(current_user)]


class RunView(BaseModel):
    """A coding job's progress, settings and any diagnostics recorded by the worker."""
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
    """The coding attempts available for one session, ordered from earliest to latest."""
    items: list[RunView]


class ReportListItem(BaseModel):
    """Metadata for choosing a stored result and finding the coding job that produced it."""
    version: int
    report_id: str
    run_id: str
    created_at: datetime


class ReportList(BaseModel):
    """The available result versions for a session in ascending version order."""
    items: list[ReportListItem]


class ReportView(ReportListItem):
    """A stored result with its version information and the original typed report body."""
    report_schema_version: str
    report: dict[str, Any] = Field(description=(
        "The typed report JSON. `tips` is trimmed to the first `show` tips set in the pipeline config; the rest is stored but not served"))  # noqa: E501


def _view(r: RunDoc) -> RunView:
    """Project the stored job onto the response fields exposed by both read routes."""
    return RunView(
        run_id=r.run_id, session_id=r.session_id, status=r.status, stage=r.stage,
        n_runs=r.n_runs, preset=r.preset, stt=r.stt, rating_id=r.rating_id,
        code_version=r.code_version, attempts=r.attempts, started=r.started, ended=r.ended,
        error=r.error, run_info=r.run_info, validation=r.validation,
    )  # fmt: skip


def _open_session(request: Request, user: AuthUser, id: str) -> SessionDoc:
    """Require that the caller owns the parent session and it is still accessible."""
    return owned_open(request.app.state.db, user.uid, id)


@router.get(
    "/runs",
    operation_id="listRuns",
    response_model=RunList,
    summary="The session's runs, oldest first",
)
def list_runs(id: ResourceId, request: Request, user: User) -> RunList:
    """Read the coding attempts for this session, ordered from earliest to latest."""
    _open_session(request, user, id)
    runs = run_docs.list_runs(request.app.state.db, user.uid, id)
    return RunList(items=[_view(r) for r in runs])


@runs_router.get(
    "/runs/{run_id}",
    operation_id="getRun",
    response_model=RunView,
    summary="One run: status, params, run_info",
)
def get_run(run_id: ResourceId, request: Request, user: User) -> RunView:
    """Read a coding job by ID, including its stage and any recorded diagnostics."""
    db= request.app.state.db
    run = run_docs.get_run_by_id(db, user.uid, run_id)
    _open_session(request, user, run.session_id)
    return _view(run)


@router.get(
    "/reports",
    operation_id="listReports",
    response_model=ReportList,
    summary="Report versions, oldest first",
)
def list_reports(id: ResourceId, request: Request, user: User) -> ReportList:
    """Find the available result versions and the coding job that produced each one."""
    _open_session(request, user, id)
    docs = report_docs.list_reports(request.app.state.db, user.uid, id)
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
    """Read the stored report body for a specific version of this session's results."""
    _open_session(request, user, id)
    d = report_docs.get_report_by_version(request.app.state.db, user.uid, id, version)
    response.headers["Cache-Control"] = "private, no-store"
    assert d.report is not None
    # The stored report keeps every tip; the product shows the first `show` (None: all).
    report = {**d.report, "tips": d.report["tips"][: miti_engine().tips_show]}
    return ReportView(
        version=d.version, report_id=d.id, run_id=d.run_id, created_at=d.created_at,
        report_schema_version=d.report_schema_version, report=report,
    )  # fmt: skip
