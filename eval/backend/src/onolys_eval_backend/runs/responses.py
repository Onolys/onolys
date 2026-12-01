"""Public saved-run projections. Internal storage fields are excluded."""

from typing import Annotated, Any, Literal, NotRequired, TypedDict

from onolys_eval.contracts import CodedSpan
from onolys_eval.metrics.comparison import Scores
from pydantic import BaseModel, Field

from onolys_eval_backend.constants import RunStatus, UnitStatus


class DatasetInput(TypedDict):
    dataset_id: str
    session_ids: list[str]


class UploadInput(TypedDict):
    upload_id: str


class Combo(TypedDict):
    model: str
    tier: str
    effort: str


class Usage(TypedDict):
    input_tokens: int
    output_tokens: int
    calls: NotRequired[int]
    cost_usd: NotRequired[float | None]


class ErrorCode(TypedDict):
    code: str


class UnitError(ErrorCode):
    message: NotRequired[str]


class SavedRun(TypedDict):
    run_id: str
    status: RunStatus


class RunSummary(SavedRun):
    launch_id: str
    created_at: str
    name: NotRequired[str | None]
    description: NotRequired[str | None]
    input: DatasetInput | UploadInput
    can_manage: bool
    engine: str
    combo: Combo
    combo_key: str
    repeats: Literal[1, 3]
    session_count: int
    session_set_hash: str
    change_goal: NotRequired[str | None]
    language: NotRequired[str | None]
    coded_span: NotRequired[CodedSpan]
    cancel_requested: NotRequired[bool | None]
    cancelled_at: NotRequired[str | None]
    total_units: int
    running_units: NotRequired[int]
    queued_units: NotRequired[int]
    completed_units: int
    done_units: int
    failed_units: int
    cancelled_units: int
    usage: Usage
    cost_usd_est: float | None
    unpriced_units: int
    error: NotRequired[ErrorCode | None]
    engine_version: int
    engine_git_sha: str
    eval_git_sha: str


class RunUnit(TypedDict):
    unit_id: str
    session_id: str
    run_id: NotRequired[str | None]
    attempt: NotRequired[int]
    final: NotRequired[bool]
    engine: str
    combo: Combo
    combo_key: str
    repeat: int
    status: UnitStatus
    error: UnitError | None
    stage: NotRequired[str]
    started: NotRequired[str | None]
    ended: NotRequired[str | None]
    run_info: NotRequired[dict[str, Any] | None]
    cost_usd_est: NotRequired[float | None]
    scores: NotRequired[Scores | None]
    warnings: NotRequired[list[str]]
    output: NotRequired[Any]


class RunDetail(RunSummary):
    units: list[RunUnit]


class RunHistory(TypedDict):
    runs: list[RunSummary]
    next_cursor: NotRequired[str | None]


class CreatedRun(SavedRun):
    engine: str
    combo_key: str


class LaunchResult(TypedDict):
    launch_id: str
    runs: list[CreatedRun]


class RerunResult(CreatedRun):
    launch_id: str


class CancelResult(SavedRun):
    cancelled_at: NotRequired[str | None]


class DeleteRequest(BaseModel):
    confirm_run_id: str


class DuplicateRun(TypedDict):
    run_id: str
    engine: str
    combo_key: str
    status: Literal["done", "queued", "running"]
    created_at: str
    engine_version: int


class DuplicateMatch(ErrorCode):
    code: Literal["duplicate_runs"]
    matches: list[DuplicateRun]


class DuplicateRunsResponse(TypedDict):
    error: DuplicateMatch


# The request validator checks strict JSON integers before the literal constraint.
Repeats = Annotated[Literal[1, 3], Field(description="Number of repetitions: 1 or 3.")]
