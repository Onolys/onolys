"""Typed report. `config/shared/schemas/report.schema.json` is generated from these models
(`tools/write_schemas.py --write`).

Item ids, summary ids and section ids are free strings defined by the protocol.
Quotes are copied into the report with `{turn_id, start, end}` (code-point offsets into the turn's
text), so a report is self-contained."""

import json
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from onolys_engine.implementation.report.base import (
    Instance,
    Line,
    ReportModel,
    Tip,
    Warning,
)
from onolys_engine.implementation.scoring.provenance import RunInfo, SttRun
from onolys_engine.implementation.scoring.result import Classifier, CodedSpan
from onolys_engine.implementation.utils.constants import SCHEMA_VERSION, SCHEMAS_DIR

Label = Literal["below_fair", "fair", "good"]


class Protocol(ReportModel):
    """Identifies the exact scoring pack used so readers can trace the rules."""
    id: str
    version: str
    pack_hash: str
    label: str


class Header(ReportModel):
    """Records the session scope and evaluation settings shown alongside the scores."""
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
    """Places a titled section in display order and can select its scoring items."""
    section: str
    title: str
    items: list[str] | None = None


class RunStats(BaseModel):
    """Shows how a rating or count varied across completed coding passes."""
    model_config = ReportModel.model_config

    mean: float | None
    min: float | None
    max: float | None
    values: list[float]


class OnolysScoreStats(RunStats):
    """Pairs the displayed figure with its spread across coding passes."""
    value: float | None


class ScorecardRow(ReportModel):
    """One overview item for a session-wide rating or a behaviour count."""
    item_id: str
    kind: Literal["global", "count"]
    label: str
    onolys: OnolysScoreStats


class Explanation(ReportModel):
    """Words and transcript excerpts that help the reader inspect a rating or count."""
    headline: str
    body: list[str]
    onolys_lines: list[Line]


class OnolysGlobal(ReportModel):
    """The representative pass's session-wide rating and evidence, including any cap."""
    score: int | None
    source: Literal["model", "capped"] | None
    reason: str | None = None
    evidence: list[Line]


class GlobalEntry(ReportModel):
    """Pairs a session-wide rating with the text and quotes that explain it."""
    item_id: str
    onolys: OnolysGlobal
    explanation: Explanation


class BehaviourEntry(ReportModel):
    """Combines a code's counts across passes with examples from the representative pass."""
    item_id: str
    onolys_count: RunStats
    instances: list[Instance]
    instances_total: Annotated[int, Field(ge=0)]
    explanation: Explanation


class SummaryReference(ReportModel):
    """The scoring pack's fair and good levels for a calculated measure."""
    fair: float
    good: float


class SummaryValue(ReportModel):
    """A calculated measure and its category when reference levels can be applied."""
    value: float | None
    label: Label | None


class SummaryEntry(ReportModel):
    """Shows a calculated measure beside the scoring pack's levels when available."""
    id: str
    label: str
    onolys: SummaryValue
    reference: SummaryReference | None
    note: str


class Method(ReportModel):
    """Reader-facing notes on how the session was coded and what the evidence can show."""
    statement: str
    limits: list[str]


class ReportRunInfo(ReportModel):
    """Records provenance for the overall evaluation and the MITI coding it contains."""
    evaluation: RunInfo
    miti: RunInfo


class Report(ReportModel):
    """The session's MITI scores, evidence and tips, with context for interpreting them."""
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
    """Build the draft 2020-12 contract used to validate published results."""
    schema = Report.model_json_schema(mode="validation")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Report",
        **schema,
    }


def schema_text() -> str:
    """Render the generated contract as indented JSON with a final newline."""
    return json.dumps(report_schema(), indent=2) + "\n"


def schema_path() -> Path:
    """Locate the committed `report.schema.json` contract."""
    return SCHEMAS_DIR / "report.schema.json"
