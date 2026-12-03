"""Typed, versioned engine output. `config/shared/schemas/miti-result.schema.json` is generated
from these models (`tools/write_schemas.py --write`); a test keeps the two in sync.

Protocol-agnostic: item ids, codes and summary ids are free strings defined by the pack."""

import json
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    PrivateAttr,
    StringConstraints,
    model_serializer,
    model_validator,
)

from onolys_engine.implementation.scoring.provenance import RunInfo
from onolys_engine.implementation.utils.constants import (
    RESULT_WARNING_CODES,
    SCHEMA_VERSION,
    SCHEMAS_DIR,
)

WarningCode = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
Offset = Annotated[int, Field(ge=0)]


class _Model(BaseModel):
    """Requires strict types and rejects extra keys in the scoring output."""
    model_config = ConfigDict(extra="forbid", strict=True)


class ResultWarning(_Model):
    """Flags a scoring or input issue, optionally identifying the affected item or turns."""
    code: WarningCode = Field(
        json_schema_extra={"examples": list(RESULT_WARNING_CODES)},
        description="Engine code (see WARNING_CODES) or a pack-defined code.",
    )
    severity: Literal["info", "warning"] = "warning"
    item_id: str | None = None
    detail: str | None = None
    affected_turn_count: PositiveInt | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


class ProtocolBlock(_Model):
    """Identifies the exact scoring rules used to produce the result."""
    id: str
    version: str
    pack_hash: str
    pack_format: str


class CodedSpan(_Model):
    """Exactly one half-open time (milliseconds) or zero-based turn range."""

    model_config = ConfigDict(extra="forbid", strict=True, json_schema_extra={
        "oneOf": [
            {"required": ["start_ms", "end_ms"], "properties": {
                "start_ms": {"type": "integer"}, "end_ms": {"type": "integer"},
                "start_turn": {"type": "null"}, "end_turn": {"type": "null"}}},
            {"required": ["start_turn", "end_turn"], "properties": {
                "start_turn": {"type": "integer"}, "end_turn": {"type": "integer"},
                "start_ms": {"type": "null"}, "end_ms": {"type": "null"}}},
        ],
    })
    start_ms: Offset | None = None
    end_ms: Offset | None = None
    start_turn: Offset | None = None
    end_turn: Offset | None = None

    @model_serializer(mode="wrap")
    def _serialize(self, handler):
        """Emit only the populated bounds so the wire format shows the selected range form."""
        return {key: value for key, value in handler(self).items() if value is not None}

    @model_validator(mode="after")
    def _range(self):
        """Require one complete time or turn range with its end strictly after its start."""
        time = self.start_ms is not None and self.end_ms is not None
        turns = self.start_turn is not None and self.end_turn is not None
        if time and self.start_turn is None and self.end_turn is None:
            start, end = self.start_ms, self.end_ms
        elif turns and self.start_ms is None and self.end_ms is None:
            start, end = self.start_turn, self.end_turn
        else:
            raise ValueError("supply exactly one complete time or turn range")
        if start >= end:
            raise ValueError("range start must be less than end")
        return self


class Instance(_Model):
    """One coded utterance. Offsets are code points into the turn's text."""

    id: str
    volley_id: str
    turn_id: str
    start: Offset
    end: Offset
    start_ms: int | None = None
    end_ms: int | None = None
    quote: str
    code: str | None
    counted: bool
    uncounted_reason: str | None = None
    rationale: str

    @model_validator(mode="after")
    def _check(self):
        """Reject reversed offsets or an exclusion reason on a counted instance."""
        if self.end < self.start:
            raise ValueError("end < start")
        if self.uncounted_reason is not None and self.counted:
            raise ValueError("uncounted_reason set on a counted instance")
        return self


class Evidence(_Model):
    """An excerpt located in a specific transcript turn to support a rating."""
    turn_id: str
    start: Offset
    end: Offset
    quote: str

    @model_validator(mode="after")
    def _check(self):
        """Reject reversed quote offsets while allowing an empty span."""
        if self.end < self.start:
            raise ValueError("end < start")
        return self


class GlobalScore(_Model):
    """A whole-session rating with its evidence and the original score before any cap."""
    score: int
    source: Literal["model", "capped"]
    raw_score: int
    reason: str
    evidence: list[Evidence]


class Reference(_Model):
    """Thresholds used to classify a calculated summary as fair or good."""
    fair: float
    good: float


class Summary(_Model):
    """A calculated scoring measure with its reference rating when available."""
    value: float | None
    label: Literal["below_fair", "fair", "good"] | None
    reference: Reference | None


class ClassifierDecision(_Model):
    """The chosen rating or code together with probabilities for candidate labels."""
    label: str
    probabilities: dict[str, Annotated[float, Field(ge=0, le=1)]]


class ClassifierPart(ClassifierDecision):
    """One part's decision with code-point offsets into its transcript turn."""

    id: str
    turn_id: str
    start: Offset
    end: Offset

    @model_validator(mode="after")
    def _check(self):
        """Reject reversed offsets for the fixed transcript part."""
        if self.end < self.start:
            raise ValueError("end < start")
        return self


class Classifier(_Model):
    """Classifier output for each transcript part and session-wide rating item."""
    parts: list[ClassifierPart]
    globals: dict[str, ClassifierDecision]


class RunResult(_Model):
    # Early tips and classifier decisions follow their run to the report.
    """The scores and transcript evidence from one independent coding pass."""
    _tip_proposals: list[dict[str, Any]] = PrivateAttr(default_factory=list)
    _classifier: Classifier | None = PrivateAttr(default=None)
    run_index: Annotated[int, Field(ge=0)]
    instances: list[Instance]
    counts: dict[str, Annotated[int, Field(ge=0)]]
    globals: dict[str, GlobalScore]
    summaries: dict[str, Summary]
    warnings: list[ResultWarning]


class Stat(_Model):
    """The spread of a count or rating across completed runs."""
    mean: float
    min: float
    max: float
    values: list[float]


class SummaryStat(_Model):
    """The spread of a summary measure across runs, allowing unavailable values."""
    mean: float | None
    min: float | None
    max: float | None
    values: list[float | None]
    label: Literal["below_fair", "fair", "good"] | None = None
    reference: Reference | None = None


class Aggregate(_Model):
    """Cross-run score statistics and the result selected as closest to the mean."""
    counts: dict[str, Stat]
    globals: dict[str, Stat]
    summaries: dict[str, SummaryStat]
    representative_run: Annotated[
        int, Field(ge=0, description="`run_index` of the run closest to the mean vector.")
    ]


class MitiResult(_Model):
    """The complete scoring output for the selected transcript span, including each run and its
    provenance."""
    schema_version: Literal[SCHEMA_VERSION]
    request_id: str | None = None
    protocol: ProtocolBlock
    language: str
    change_goal: str | None = None
    coded_span: CodedSpan | None = None
    subject_speaker: str
    n_runs: Annotated[int, Field(ge=1)]
    results: Annotated[list[RunResult], Field(min_length=1)]
    aggregate: Aggregate
    warnings: list[ResultWarning]
    run_info: RunInfo

    @model_validator(mode="after")
    def _check(self):
        """Require the representative index to point to a run actually in the result."""
        if self.aggregate.representative_run not in {r.run_index for r in self.results}:
            raise ValueError("representative_run is not a run_index in results")
        return self


def result_schema() -> dict[str, Any]:
    """Build the validation contract for stored coding artifacts using JSON Schema 2020-12."""
    schema = MitiResult.model_json_schema(mode="validation")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "MitiResult",
        **schema,
    }


def schema_text() -> str:
    """Render the validation contract as indented JSON with a final newline."""
    return json.dumps(result_schema(), indent=2) + "\n"


def schema_path() -> Path:
    """Locate the committed `miti-result.schema.json` contract."""
    return SCHEMAS_DIR / "miti-result.schema.json"
