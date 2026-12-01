"""Eval run request models and the input errors raised while validating them."""

import re

from onolys_engine import MAX_CHANGE_GOAL_CHARS
from onolys_eval.constants import EVALUATION_IDS
from onolys_eval.contracts import CodedSpan
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from onolys_eval_backend.catalog import IDENTIFIER
from onolys_eval_backend.constants import (
    MAX_DESCRIPTION_CHARS,
    MAX_RUN_NAME_CHARS,
)
from onolys_eval_backend.runs.responses import Repeats


class InputRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: str | None = None
    session_ids: list[str] | None = None
    upload_id: str | None = None

    @model_validator(mode="after")
    def one_source(self):
        if self.upload_id is not None:
            if (
                not re.fullmatch(r"[A-Za-z0-9_-]+", self.upload_id)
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
    model_config = ConfigDict(extra="forbid")
    models: list[str] = Field(default_factory=list)
    tiers: list[str] = Field(default_factory=list)
    efforts: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique(self):
        if any(len(set(v)) != len(v) for v in (self.models, self.tiers, self.efforts)):
            raise ValueError("Invalid run selection")
        return self


class RunMetadata(BaseModel):
    name: str | None = Field(default=None, max_length=MAX_RUN_NAME_CHARS)
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_CHARS)


class RunRequest(RunMetadata):
    model_config = ConfigDict(extra="forbid")
    input: InputRef
    engines: list[str] = Field(min_length=1)
    selection: Selection = Field(default_factory=Selection)
    repeats: Repeats = 1
    allow_duplicates: StrictBool = False
    share_reference: StrictBool = False
    change_goal: str | None = Field(default=None, min_length=1, max_length=MAX_CHANGE_GOAL_CHARS)
    language: str | None = Field(default=None, min_length=1, max_length=64)
    coded_span: CodedSpan = None

    @field_validator("repeats", mode="before")
    @classmethod
    def check_repeats(cls, value):
        if type(value) is not int:
            raise ValueError("Invalid repeat count")
        return value

    @model_validator(mode="after")
    def check_selection(self):
        if (
            len(set(self.engines)) != len(self.engines)
            or not set(self.engines) <= set(EVALUATION_IDS)
        ):
            raise ValueError("Invalid run selection")
        if self.share_reference and not self.input.dataset_id:
            raise ValueError("Only reference dataset runs can be shared")
        if self.input.dataset_id and self.coded_span is not None:
            raise ValueError("Dataset spans come from the manifest")
        return self


class RerunRequest(BaseModel):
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
