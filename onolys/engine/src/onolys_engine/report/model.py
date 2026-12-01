"""Typed report. `evaluations/miti/schemas/report.schema.json` is generated from these models
(`python -m onolys_engine.report.model --write`).

Item ids, summary ids and section ids are free strings defined by the protocol.
Quotes are copied into the report with `{turn_id, start, end}` (code-point offsets into the turn's
text), so a report is self-contained."""

import json
import sys
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from onolys_engine.constants import EVALUATIONS_DIR, MITI_EVALUATION, SCHEMA_VERSION
from onolys_engine.report.base import (
    Instance,
    Line,
    ReportModel,
    Tip,
    Warning,
)
from onolys_engine.scoring.provenance import RunInfo, SttRun
from onolys_engine.scoring.result import Classifier, CodedSpan

Label = Literal["below_fair", "fair", "good"]


class Protocol(ReportModel):
    id: str
    version: str
    pack_hash: str
    label: str


class Header(ReportModel):
    change_goal: str
    protocol: Protocol
    language: str
    coded_span: CodedSpan | None
    subject_speaker: str
    n_runs: Annotated[int, Field(ge=1)]
    models: dict[str, str] = Field(description="route name -> litellm id")
    stt: SttRun | None = Field(description="The transcript's typed SttRun; null for text-only.")
    preset: str | None
    code_version: str
    params: dict[str, Any]


class LayoutEntry(ReportModel):
    section: str
    title: str
    items: list[str] | None = None


class RunStats(BaseModel):
    model_config = ReportModel.model_config

    mean: float | None
    min: float | None
    max: float | None
    values: list[float]


class OnolysScoreStats(RunStats):
    value: float | None


class ScorecardRow(ReportModel):
    item_id: str
    kind: Literal["global", "count"]
    label: str
    onolys: OnolysScoreStats


class Explanation(ReportModel):
    headline: str
    body: list[str]
    onolys_lines: list[Line]


class OnolysGlobal(ReportModel):
    score: int | None
    source: Literal["model", "default", "capped"] | None
    reason: str | None = None
    evidence: list[Line]


class GlobalEntry(ReportModel):
    item_id: str
    onolys: OnolysGlobal
    explanation: Explanation


class BehaviourEntry(ReportModel):
    item_id: str
    onolys_count: RunStats
    instances: list[Instance]
    instances_total: Annotated[int, Field(ge=0)]
    explanation: Explanation


class SummaryReference(ReportModel):
    fair: float
    good: float


class SummaryValue(ReportModel):
    value: float | None
    label: Label | None


class SummaryEntry(ReportModel):
    id: str
    label: str
    onolys: SummaryValue
    reference: SummaryReference | None
    note: str


class Method(ReportModel):
    statement: str
    limits: list[str]


class ReportRunInfo(ReportModel):
    evaluation: RunInfo
    miti: RunInfo


class Report(ReportModel):
    schema_version: Literal[SCHEMA_VERSION]
    request_id: str | None = None
    created_at: str
    header: Header
    layout: list[LayoutEntry]
    scorecard: list[ScorecardRow]
    globals: list[GlobalEntry]
    behaviours: list[BehaviourEntry]
    summaries: list[SummaryEntry]
    tips: list[Tip]
    method: Method
    warnings: list[Warning]
    run_info: ReportRunInfo
    classifier: Classifier | None = None


def report_schema() -> dict[str, Any]:
    schema = Report.model_json_schema(mode="validation")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Report",
        **schema,
    }


def schema_text() -> str:
    return json.dumps(report_schema(), indent=2) + "\n"


def schema_path() -> Path:
    return EVALUATIONS_DIR / MITI_EVALUATION / "schemas" / "report.schema.json"


if __name__ == "__main__":
    if "--write" in sys.argv:
        schema_path().write_text(schema_text())
    else:
        sys.stdout.write(schema_text())

