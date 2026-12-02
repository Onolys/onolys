"""Report leaf models shared by the report and the tips: warnings, quoted lines and tips."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

from onolys_engine.implementation.scoring.result import Offset, WarningCode
from onolys_engine.implementation.utils.constants import REPORT_WARNING_CODES


class ReportModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Warning(ReportModel):  # noqa: A001 - name matches the report format
    code: WarningCode = Field(
        json_schema_extra={"examples": list(REPORT_WARNING_CODES)},
        description="Report code (see WARNING_CODES), a result warning code or a pack code.",
    )
    item_id: str | None = None
    affected_turn_count: PositiveInt | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


class Line(BaseModel):
    """A quote located in a turn. `start`/`end` are code-point offsets into the turn's text."""

    # A base of its own (not a `ReportModel` subclass) so `Instance` and `AuditEvidence` stay one
    # level below it.
    model_config = ReportModel.model_config

    turn_id: str
    start: Offset
    end: Offset
    quote: str

    @model_validator(mode="after")
    def _check(self):
        if self.end < self.start:
            raise ValueError("end < start")
        return self


class Instance(Line):
    id: str
    rationale: str


class TipQuote(ReportModel):
    turn_id: str
    start: Offset
    end: Offset
    text: str

    @model_validator(mode="after")
    def _check(self):
        if self.end < self.start:
            raise ValueError("end < start")
        return self


class Tip(ReportModel):
    title: str | None = Field(default=None, exclude_if=lambda value: value is None)
    rank: Annotated[int, Field(ge=1)]
    item_id: str
    observation: str
    quote: TipQuote
    alternative: str
    why_it_matters: str
