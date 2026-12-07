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
from onolys_engine import CodedSpan
from pydantic import BaseModel, ConfigDict, Field

from onolys_api.auth.deps import AuthUser, current_user
from onolys_api.flags.deps import require_flag
from onolys_api.pipeline.engine import miti_engine
from onolys_api.pipeline.start import create_run
from onolys_api.reports import docs as report_docs
from onolys_api.runs import docs as run_docs
from onolys_api.runs.docs import OutputValidation, RunDoc
from onolys_api.sessions.creation import SessionRef
from onolys_api.sessions.lifecycle import owned_open
from onolys_api.sessions.models import SessionDoc, SttInfo
from onolys_api.utils.constants import MAX_REPORT_VERSION, SESSION_RUNNING
from onolys_api.utils.errors import ERROR_RESPONSES
from onolys_api.utils.ids import ResourceId

router = APIRouter(prefix="/sessions/{id}", tags=["runs"], responses=ERROR_RESPONSES)
runs_router = APIRouter(tags=["runs"], responses=ERROR_RESPONSES)
User = Annotated[AuthUser, Depends(current_user)]


class RunRequest(BaseModel):
    """Optional overrides for a coding job that reuses the session's transcript."""
    model_config = ConfigDict(extra="forbid")

    coded_span: CodedSpan | None = Field(
        None, description="Half-open milliseconds or zero-based turn range; null codes all turns."
    )
    n_runs: int | None = Field(None, ge=1, le=5, description="Default: the session's")
    preset: str | None = Field(None, max_length=64, description="Allowlisted; LLM routes only")


class RunStarted(BaseModel):
    """Acknowledgement with the identifier clients can use to follow the queued job."""
    run_id: str
    session: SessionRef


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
        "The typed report JSON. `tips` is trimmed to the first `show` tips set in the pipeline "
        "config; the rest is stored but not served"))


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


@router.post(
    "/runs",
    operation_id="startRun",
    dependencies=[Depends(require_flag("coding_miti"))],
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
    """Queue the first coding job once a transcript and confirmed clinician are available."""
    body = body or RunRequest()
    run_id = create_run(
        request.app.state.db, request.app.state.queue,
        request.app.state.settings, request.app.state.presets, user.uid, id,
        n_runs=body.n_runs, preset=body.preset, coded_span=body.coded_span,
        override_coded_span="coded_span" in body.model_fields_set,
        request_id=getattr(request.state, "request_id", None),
    )
    return RunStarted(run_id=run_id, session=SessionRef(id=id, status=SESSION_RUNNING))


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
