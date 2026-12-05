"""Run request models, input errors and the public saved-run projections.

Internal storage fields are excluded from the projections."""

import re
from typing import Annotated, Any, Literal, NotRequired, TypedDict

from onolys_engine import MAX_CHANGE_GOAL_CHARS, CodedSpan, Engine
from onolys_eval.metrics.comparison import Scores
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from onolys_eval_backend.catalog import IDENTIFIER
from onolys_eval_backend.constants import (
    DOC_ID_PATTERN,
    MAX_DESCRIPTION_CHARS,
    MAX_RUN_NAME_CHARS,
    RunStatus,
    RunTask,
    UnitStatus,
)


class DatasetInput(TypedDict):
    """A reference dataset and the sessions selected from its manifest."""
    dataset_id: str
    session_ids: list[str]


class UploadInput(TypedDict):
    """A saved upload used as the only session for a run."""
    upload_id: str


class Combo(TypedDict):
    """One model configuration combining a model, a tier and a reasoning effort."""
    model: str
    tier: str
    effort: str


class Usage(TypedDict):
    """Token counts for completed work, with call count and cost when available."""
    input_tokens: int
    output_tokens: int
    calls: NotRequired[int]
    cost_usd: NotRequired[float | None]


class ErrorCode(TypedDict):
    """A public error identifier that clients can look up in the error catalog."""
    code: str


class UnitError(ErrorCode):
    """A unit failure with an error code and optional client-facing detail."""
    message: NotRequired[str]


class SavedRun(TypedDict):
    """The identity and current state of a persisted evaluation run."""
    run_id: str
    status: RunStatus


class RunSummary(SavedRun):
    """The saved configuration and progress shown in run history."""
    launch_id: str
    created_at: str
    name: NotRequired[str | None]
    description: NotRequired[str | None]
    input: DatasetInput | UploadInput
    can_manage: bool
    task: RunTask
    engine: str
    combo: Combo
    combo_key: str
    repeats: Literal[1, 3]
    session_count: int
    session_set_hash: str
    change_goal: NotRequired[str | None]
    language: NotRequired[str | None]
    coded_span: NotRequired[CodedSpan | None]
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
    """The progress and available results for one planned session repeat."""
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
    """A saved run with its per-unit progress and results summary."""
    units: list[RunUnit]


class RunHistory(TypedDict):
    """One page of visible runs with a cursor when more results are available."""
    runs: list[RunSummary]
    next_cursor: NotRequired[str | None]


class CreatedRun(SavedRun):
    """A newly saved run for one evaluation and model configuration."""
    engine: str
    combo_key: str


class LaunchResult(TypedDict):
    """The runs created together from one selection of evaluations and model configurations."""
    launch_id: str
    runs: list[CreatedRun]


class RerunResult(CreatedRun):
    """A fresh run and its launch ID, created from a saved configuration."""
    launch_id: str


class CancelResult(SavedRun):
    """The run state and recorded cancellation time after a cancellation request."""
    cancelled_at: NotRequired[str | None]


class DeleteRequest(BaseModel):
    """Confirm which saved run to delete by repeating its ID."""
    confirm_run_id: str


class DuplicateRun(TypedDict):
    """A visible active or completed run matching the requested execution settings."""
    run_id: str
    engine: str
    combo_key: str
    status: Literal["done", "queued", "running"]
    created_at: str
    engine_version: int


class DuplicateMatch(ErrorCode):
    """A duplicate warning with the existing runs that match the launch."""
    code: Literal["duplicate_runs"]
    matches: list[DuplicateRun]


class DuplicateRunsResponse(TypedDict):
    """A conflict response listing the runs that already use the requested settings."""
    error: DuplicateMatch


# The request validator checks strict JSON integers before the literal constraint.
Repeats = Annotated[Literal[1, 3], Field(description="Number of repetitions: 1 or 3.")]


class InputRef(BaseModel):
    """The source of the transcripts for a run, either dataset sessions or a saved upload."""
    model_config = ConfigDict(extra="forbid")
    dataset_id: str | None = None
    session_ids: list[str] | None = None
    upload_id: str | None = None

    @model_validator(mode="after")
    def one_source(self):
        """Require a valid upload ID alone or a dataset ID with distinct session IDs."""
        if self.upload_id is not None:
            if (
                not re.fullmatch(DOC_ID_PATTERN, self.upload_id)
                or self.dataset_id is not None
                or self.session_ids is not None
            ):
                raise ValueError("Invalid input reference")
        elif (
            not self.dataset_id
            or not IDENTIFIER.fullmatch(self.dataset_id)
            or not self.session_ids
            or len(set(self.session_ids)) != len(self.session_ids)
        ):
            raise ValueError("Invalid input reference")
        return self


class Selection(BaseModel):
    """The models, tiers and reasoning efforts to expand into run configurations."""
    model_config = ConfigDict(extra="forbid")
    models: list[str] = Field(default_factory=list)
    tiers: list[str] = Field(default_factory=list)
    efforts: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique(self):
        """Reject repeated choices within any of the three selection lists."""
        if any(len(set(v)) != len(v) for v in (self.models, self.tiers, self.efforts)):
            raise ValueError("Invalid run selection")
        return self


class RunMetadata(BaseModel):
    """Optional text shown alongside a saved run in history."""
    name: str | None = Field(default=None, max_length=MAX_RUN_NAME_CHARS)
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_CHARS)


class RunRequest(RunMetadata):
    """Inputs and execution choices used to create a launch of evaluation runs."""
    model_config = ConfigDict(extra="forbid")
    input: InputRef
    task: RunTask = "coding"
    engines: list[str] = Field(
        default_factory=list,
        description="Evaluations to run; required for coding and empty for clinician detection.",
    )
    selection: Selection = Field(default_factory=Selection)
    repeats: Repeats = 1
    allow_duplicates: StrictBool = False
    share_reference: StrictBool = False
    change_goal: str | None = Field(default=None, min_length=1, max_length=MAX_CHANGE_GOAL_CHARS)
    language: str | None = Field(default=None, min_length=1, max_length=64)
    coded_span: CodedSpan | None = None

    @field_validator("repeats", mode="before")
    @classmethod
    def check_repeats(cls, value):
        """Require a JSON integer before checking the allowed repeat counts."""
        if type(value) is not int:
            raise ValueError("Invalid repeat count")
        return value

    @model_validator(mode="after")
    def check_selection(self):
        """Validate evaluation IDs and enforce the dataset rules for sharing and coded spans."""
        if self.task == "coding":
            if (
                not self.engines
                or len(set(self.engines)) != len(self.engines)
                or not set(self.engines) <= set(Engine.evaluations())
            ):
                raise ValueError("Invalid run selection")
        elif self.engines:
            raise ValueError("Clinician detection takes no engines")
        if self.share_reference and not self.input.dataset_id:
            raise ValueError("Only reference dataset runs can be shared")
        if self.input.dataset_id and self.coded_span is not None:
            raise ValueError("Dataset spans come from the manifest")
        return self


class RerunRequest(BaseModel):
    """Optionally replace the display name when creating a run from saved inputs."""
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=MAX_RUN_NAME_CHARS)


class DuplicateRuns(Exception):
    """Existing queued, running, or completed runs with the requested settings."""

    def __init__(self, matches: list[dict]):
        super().__init__("Duplicate runs")
        self.matches = matches


class RunInputError(ValueError):
    """A client-fixable input problem whose message is safe to show."""


class ModelKindMismatch(RunInputError):
    """A selected model cannot be used with the evaluation's coder."""

    def __init__(self, engine: str, model: str):
        super().__init__(f"Evaluation {engine!r} cannot use model {model!r}.")
        self.detail = {
            "code": "model_kind_mismatch",
            "message": str(self),
            "engine": engine,
            "model": model,
        }


class SavedInputUnavailable(Exception):
    """A rerun's pinned session is gone or no longer matches what was saved (HTTP 409)."""
