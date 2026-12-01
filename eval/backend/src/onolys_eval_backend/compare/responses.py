"""Wire shapes for reports and compare projections."""

from typing import Any, NotRequired, TypedDict

from onolys_engine import Tip
from onolys_eval.contracts import CodedSpan

from onolys_eval_backend.constants import RunStatus

# Preserve the JSON number form emitted by the metrics and saved scores.
Number = int | float


class NA(TypedDict):
    reason: str


class CompareCoverage(TypedDict):
    eval_status: RunStatus
    cancelled_at: str | None
    runs_done: int
    runs_total: int


class ComparePairing(TypedDict):
    paired: int
    of: int


class CompareCombo(TypedDict):
    combo_key: str
    label: str
    engine: str
    engine_version: int
    status: RunStatus
    failed_units: int
    model: str | None
    tier: str | None
    effort: str | None


class Exclusion(TypedDict):
    session_id: str
    combo_key: str | None
    reason: str
    repeat: NotRequired[int]
    metric: NotRequired[str]
    failed_code: NotRequired[str]  # error code of a failed run (reason == "failed")


class CompareEnvelope(TypedDict):
    run_ids: list[str]
    pairing: ComparePairing
    has_human: bool
    coverage: CompareCoverage
    session_labels: dict[str, str]
    excluded: list[Exclusion]


class CompareCommon(CompareEnvelope):
    combos: list[CompareCombo]


class Evidence(TypedDict):
    turn_id: str
    quote: str


class Snippet(TypedDict):
    session_id: str
    combo_key: str
    repeat: int
    rationale: str
    withheld: bool
    turn_id: NotRequired[str]
    quote: NotRequired[str | None]
    quote_verified: NotRequired[bool]
    evidence: NotRequired[list[Evidence]]


class HumanNote(TypedDict):
    session_id: str
    turn_id: str
    note: str


class ReasoningGroup(TypedDict):
    code: str
    snippets: list[Snippet]
    human_notes: NotRequired[list[HumanNote]]


class CompareReasoning(CompareCommon):
    groups: list[ReasoningGroup]
    next_cursor: str | None


class TranscriptTurn(TypedDict):
    id: str
    speaker: str
    is_clinician: bool
    text: str
    start_ms: NotRequired[int | None]
    end_ms: NotRequired[int | None]


class LaneReason(TypedDict):
    code: str
    quote: str | None
    rationale: NotRequired[str]
    withheld: NotRequired[bool]


class ModelLane(TypedDict):
    missing: str | None
    n: int
    repeats: int
    repeat_indices: list[int]
    turns: dict[str, list[list[str]]]
    supports_reasons: bool
    reasons: dict[str, list[list[LaneReason]]]


class HumanCodes(TypedDict):
    codes: list[str]
    note: str | None


class LineLabel(HumanCodes):
    turn_id: str


class LineGold(TypedDict):
    coded_span: NotRequired[CodedSpan]
    counts: dict[str, int]
    globals: dict[str, int]
    quality_label: str | None
    utterance_codes: list[LineLabel] | None


class LineGlobals(TypedDict):
    human: dict[str, Number]
    combos: dict[str, list[dict[str, Number]]]


class CompareLines(CompareCommon):
    session_id: str
    turns: list[TranscriptTurn]
    gold: LineGold
    missing: str | None
    lanes: dict[str, ModelLane | dict[str, list[str]]]
    disagreement: dict[str, bool]
    globals: LineGlobals
    dataset_notes: list[str]


class SessionUnavailable(TypedDict):
    session_id: str
    reason: str


class CompareAllLines(TypedDict):
    sessions: list[CompareLines]
    unavailable: list[SessionUnavailable]


class GlobalReason(TypedDict):
    reason: NotRequired[str]
    withheld: NotRequired[bool]
    evidence: list[Evidence]


class GlobalRepeat(TypedDict):
    repeat: int
    globals: dict[str, Number]
    reasons: dict[str, GlobalReason]
    tips: list[Tip]
    na: NotRequired[NA]


class GlobalSession(TypedDict):
    session_id: str
    human: dict[str, Number]
    runs: dict[str, list[GlobalRepeat]]


class CompareGlobals(TypedDict):
    sessions: list[GlobalSession]


class LineMatch(TypedDict):
    session_id: str
    matched_lines: int | None


class CompareLineMatches(TypedDict):
    sessions: list[LineMatch]


class Aligned(TypedDict):
    aligned: int


class LineAgreementCell(Aligned):
    value: Number | None
    na: NotRequired[NA]


class LineAgreementRow(TypedDict):
    session_id: str
    human: Aligned
    runs: dict[str, LineAgreementCell]


class CompareLineTable(TypedDict):
    rows: list[LineAgreementRow]
    missing: NotRequired[str]


class TurnAgreement(TypedDict):
    k: int
    r: int


class PopupLane(TypedDict):
    missing: str | None
    codes: list[list[str]]
    rationales: list[Snippet]
    agree: TurnAgreement | None


class CompareTurn(CompareEnvelope):
    session_id: str
    turn_id: str
    text: str
    human: HumanCodes | None
    missing: str | None
    combos: dict[str, PopupLane]


class ReportSummary(TypedDict):
    id: str
    title: str


class ReportCode(TypedDict):
    id: str
    label: str
    definition: str


class Reports(TypedDict):
    evaluation: str
    tabs: list[ReportSummary]
    codes: list[ReportCode]


class ReportRow(TypedDict):
    metric: str
    combo: str
    item: str | None
    session: str | None
    value: Number | None
    n: int
    of: int
    repeats: int
    na: NA | None
    best: bool
    extra: dict[str, Any]


ReportChart = TypedDict("ReportChart", {"use": str, "with": dict[str, Any]})


class ReportSection(TypedDict):
    id: str
    title: str
    caption: str
    chart: ReportChart
    collapsed: bool
    rows: list[ReportRow]
    cohort: ComparePairing | None
    notes: list[str]


class Progress(TypedDict):
    done_units: int
    total_units: int


class LabelCoverage(TypedDict):
    counts: list[str]
    globals: list[str]
    line_labels: bool


class ReportHeader(TypedDict):
    name: str | None
    dataset_id: str | None
    sessions: int
    repeats: int
    progress: Progress
    line_sessions: NotRequired[list[LineMatch]]
    pairing: ComparePairing
    label_coverage: LabelCoverage | None
    coverage: CompareCoverage


class ReportMeta(CompareCommon):
    header: ReportHeader
    cohorts: dict[str, ComparePairing]


class Report(TypedDict):
    title: str
    sections: list[ReportSection]
    meta: ReportMeta
