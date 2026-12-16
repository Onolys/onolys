"""Wire shapes for reports and compare projections."""

from typing import Any, NotRequired, TypedDict

from onolys_engine import CodedSpan, Tip

from onolys_eval_backend.constants import RunStatus

# Preserve the JSON number form emitted by the metrics and saved scores.
Number = int | float


class NA(TypedDict):
    """A reason a value could not be computed or displayed for the selection."""
    reason: str


class CompareCoverage(TypedDict):
    """Overall run status and completion counts, including the latest cancellation if any."""
    eval_status: RunStatus
    cancelled_at: str | None
    runs_done: int
    runs_total: int


class ComparePairing(TypedDict):
    """Out of all sessions, count those with results for every selected run. For each metric, count
    sessions with defined values for the label and each run out of sessions with a human label."""
    paired: int
    of: int


class CompareCombo(TypedDict):
    """A selected run's display label, recorded engine settings and completion status."""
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
    """Why a session or repeat was omitted from a comparison or a specific metric."""
    session_id: str
    combo_key: str | None
    reason: str
    repeat: NotRequired[int]
    metric: NotRequired[str]
    failed_code: NotRequired[str]  # error code of a failed run (reason == "failed")


class CompareEnvelope(TypedDict):
    """Selection details shared by the comparison views, including pairing and exclusions."""
    run_ids: list[str]
    pairing: ComparePairing
    has_human: bool
    coverage: CompareCoverage
    session_labels: dict[str, str]
    excluded: list[Exclusion]


class CompareCommon(CompareEnvelope):
    """Shared comparison details with an ordered list of the selected runs for display."""
    combos: list[CompareCombo]


class Evidence(TypedDict):
    """An excerpt tied to the transcript turn supporting a code or rating."""
    turn_id: str
    quote: str


class Snippet(TypedDict):
    """An excerpt or rationale shown for a specific session, run and repeat."""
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
    """A human coder's note attached to one turn in the source session."""
    session_id: str
    turn_id: str
    note: str


class ReasoningGroup(TypedDict):
    """Saved coding explanations and any human annotations grouped under one code."""
    code: str
    snippets: list[Snippet]
    human_notes: NotRequired[list[HumanNote]]


class CompareReasoning(CompareCommon):
    """One page of saved coding explanations, with a cursor for further results when available."""
    groups: list[ReasoningGroup]
    next_cursor: str | None


class TranscriptTurn(TypedDict):
    """A speaker's contribution inside the displayed coded span, with timing when available."""
    id: str
    speaker: str
    is_clinician: bool
    text: str
    start_ms: NotRequired[int | None]
    end_ms: NotRequired[int | None]


class LaneReason(TypedDict):
    """Saved evidence for a model-assigned code, with rationale text when supported."""
    code: str
    quote: str | None
    rationale: NotRequired[str]
    withheld: NotRequired[bool]


class ModelLane(TypedDict):
    """One run's turn-by-turn codes and evidence across the repeats available for a session."""
    missing: str | None
    n: int
    repeats: int
    repeat_indices: list[int]
    turns: dict[str, list[list[str]]]
    supports_reasons: bool
    reasons: dict[str, list[list[LaneReason]]]


class HumanCodes(TypedDict):
    """Human-assigned codes for one transcript turn, with any annotation."""
    codes: list[str]
    note: str | None


class LineLabel(HumanCodes):
    """A human coder's annotation keyed to the corresponding transcript turn."""
    turn_id: str


class LineGold(TypedDict):
    """Human reference labels for a session, including any supplied turn annotations."""
    coded_span: NotRequired[CodedSpan | None]
    counts: dict[str, int]
    globals: dict[str, int]
    quality_label: str | None
    utterance_codes: list[LineLabel] | None


class LineGlobals(TypedDict):
    """Human reference ratings and model ratings by run and repeat for one session."""
    human: dict[str, Number]
    combos: dict[str, list[dict[str, Number]]]


class CompareLines(CompareCommon):
    """The session transcript and side-by-side coding results, with disagreements marked by turn."""
    session_id: str
    turns: list[TranscriptTurn]
    gold: LineGold
    missing: str | None
    lanes: dict[str, ModelLane | dict[str, list[str]]]
    disagreement: dict[str, bool]
    globals: LineGlobals
    dataset_notes: list[str]


class SessionUnavailable(TypedDict):
    """Why a session could not be included in the transcript comparison."""
    session_id: str
    reason: str


class CompareAllLines(TypedDict):
    """Transcript comparisons for available sessions, with reasons for any sessions omitted."""
    sessions: list[CompareLines]
    unavailable: list[SessionUnavailable]


class GlobalReason(TypedDict):
    """Evidence for a saved global rating, with an explanation when the engine supports it."""
    reason: NotRequired[str]
    withheld: NotRequired[bool]
    evidence: list[Evidence]


class GlobalRepeat(TypedDict):
    """Global ratings and tips from one repeat, or a reason the output is unavailable."""
    repeat: int
    globals: dict[str, Number]
    reasons: dict[str, GlobalReason]
    tips: list[Tip]
    na: NotRequired[NA]


class GlobalSession(TypedDict):
    """A session's human global ratings and the saved repeats for each selected run."""
    session_id: str
    human: dict[str, Number]
    runs: dict[str, list[GlobalRepeat]]


class CompareGlobals(TypedDict):
    """Session-by-session global rating results for the selected runs and rating items."""
    sessions: list[GlobalSession]


class LineMatch(TypedDict):
    """How many human-labeled turns align with the shared coded transcript for a session."""
    session_id: str
    matched_lines: int | None


class CompareLineMatches(TypedDict):
    """Per-session counts of human-labeled turns found in the shared coded transcript."""
    sessions: list[LineMatch]


class Aligned(TypedDict):
    """The number of human-labeled transcript turns that could be lined up for scoring."""
    aligned: int


class LineAgreementCell(Aligned):
    """A run's agreement score on aligned turns in one session, or why the score is unavailable."""
    value: Number | None
    na: NotRequired[NA]


class LineAgreementRow(TypedDict):
    """One session's aligned human labels and the agreement results for each selected run."""
    session_id: str
    human: Aligned
    runs: dict[str, LineAgreementCell]


class CompareLineTable(TypedDict):
    """Session-level agreement results, or an explanation when the table is unavailable."""
    rows: list[LineAgreementRow]
    missing: NotRequired[str]


class TurnAgreement(TypedDict):
    """Matching repeats out of all available repeats, counting only human-labeled codes."""
    k: int
    r: int


class PopupLane(TypedDict):
    """One run's codes, rationale excerpts and human agreement for the selected transcript turn."""
    missing: str | None
    codes: list[list[str]]
    rationales: list[Snippet]
    agree: TurnAgreement | None


class CompareTurn(CompareEnvelope):
    """The selected transcript turn with its human annotation and coding details for each run."""
    session_id: str
    turn_id: str
    text: str
    context: NotRequired[list[TranscriptTurn]]
    human: HumanCodes | None
    missing: str | None
    combos: dict[str, PopupLane]


class ReportSummary(TypedDict):
    """A report tab's display title and the identifier clients use to request its contents."""
    id: str
    title: str


class ReportCode(TypedDict):
    """A coding category's display label and definition for interpreting report results."""
    id: str
    label: str
    definition: str


class Reports(TypedDict):
    """The available report tabs and code definitions for the selected evaluation."""
    evaluation: str
    tabs: list[ReportSummary]
    codes: list[ReportCode]


class ReportRow(TypedDict):
    """One metric result for a run, with its sample size and any reason a value is unavailable."""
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
    """A report's chart and metric rows, with cohort details and explanatory notes when supplied."""
    id: str
    title: str
    caption: str
    chart: ReportChart
    collapsed: bool
    rows: list[ReportRow]
    cohort: ComparePairing | None
    notes: list[str]


class Progress(TypedDict):
    """Completed work out of all planned units for the selected runs."""
    done_units: int
    total_units: int


class LabelCoverage(TypedDict):
    """Which counts, ratings and turn annotations the dataset covers."""
    counts: list[str]
    globals: list[str]
    line_labels: bool


class ReportHeader(TypedDict):
    """Dataset, progress and label coverage details shown above the report's metric sections."""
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
    """Report-level comparison context, including the run selection and metric cohorts."""
    header: ReportHeader
    cohorts: dict[str, ComparePairing]


class Report(TypedDict):
    """One requested report tab with its metric sections and the context needed to read them."""
    title: str
    sections: list[ReportSection]
    meta: ReportMeta
