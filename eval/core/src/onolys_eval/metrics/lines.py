"""Line alignment, presence-based P/R/F1 and confusion per combo. Pure: no I/O, no clock.

Aligned lines = clinician turns of the session (already inside the coded span) that have a gold
`utterance_codes` row. Universe L = codes the dataset labels; codes outside L are masked on both
sides. Gold codes and report `item_id`s are the same ids (`COUNT_IDS`), so no renaming is needed.
A combo's codes on a turn = the set of `item_id`s with a counted instance there; an empty set is
"none" (only engines with line output). Each repeat is scored alone, repeats are averaged within a
session, sessions then count equally. Confusion counts are pooled (summed) over sessions after the
repeat mean. A line with several codes spreads its weight over several cells (see `confusion_cells`),
so the matrix total is not the number of aligned lines.
"""
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..constants import supports_lines
from ..gold import COUNT_IDS
from ..summary.gold_view import GoldProjection
from ..summary.projections import ParsedRun, TurnView
from .formulas import precision_recall_f1
from .registry import MetricResult, Row, metric

NO_LINE_OUTPUT = "no line-level output"
NONE = "none"
MISSING_HUMAN = "human"
NO_HUMAN_LINE_LABELS = "no human line labels"


@dataclass(frozen=True)
class LineSession:
    """In-span turns, human labels, and model repeats for scoring one interview by turn."""
    session_id: str
    human: GoldProjection
    turns: Sequence[TurnView]  # transcript turns inside the coded span
    runs: Mapping[str, Sequence[ParsedRun]]  # combo_key -> final-attempt done runs


@dataclass
class ComboLines:
    """Per-code scores, exact turn matches, and pooled confusion counts for one combo."""
    lane: str | None = None  # NO_LINE_OUTPUT for engines without line output
    sessions: int = 0
    repeats: int = 0  # max repeats over sessions
    aligned: int = 0
    per_code: dict[str, dict[str, float | None]] = field(default_factory=dict)  # code -> p/r/f1
    macro_f1: float | None = None
    line_accuracy: float | None = None
    confusion: dict[str, dict[str, float]] = field(default_factory=dict)  # human row -> col -> n


@dataclass
class LineMetrics:
    """Line scoring results by combo over the dataset's labeled codes."""
    missing: str | None = None  # "human": no human line labels
    codes_labeled: tuple[str, ...] = ()
    dataset_notes: list[str] = field(default_factory=list)
    combos: dict[str, ComboLines] = field(default_factory=dict)


def _mean(values: Sequence[float]) -> float | None:
    """Average available observations, using None for an empty sample."""
    return sum(values) / len(values) if values else None


def aligned(s: LineSession, universe: frozenset[str]) -> list[tuple[str, frozenset[str]]]:
    """Pair clinician turns with human code sets restricted to the scored codes."""
    gold = {row.turn_id: frozenset(row.codes) & universe for row in s.human.utterance_codes or ()}
    return [(t.id, gold[t.id]) for t in s.turns if t.is_clinician and t.id in gold]


def confusion_cells(gold: Collection[str], pred: Collection[str]) -> dict[tuple[str, str], float]:
    """Confusion weight (row code, column code) one line adds, from the row side's and column side's code sets.

    Each shared code counts once on the diagonal. A leftover row code pairs with the column side's leftover
    codes (splitting its weight between them), or else with all the column codes, or with `none` when that
    side has no code; leftover column codes pair with the row codes the same way. Two empty sets count `none`.
    """
    gold, pred = set(gold), set(pred)
    cells: dict[tuple[str, str], float] = {}

    def add(row: str, col: str, weight: float) -> None:
        cells[row, col] = cells.get((row, col), 0) + weight

    if not gold and not pred:
        return {(NONE, NONE): 1}
    for code in gold & pred:
        add(code, code, 1)
    gold_left, pred_left = sorted(gold - pred), sorted(pred - gold)
    if gold_left and pred_left:
        for row in gold_left:
            for col in pred_left:
                add(row, col, 1 / len(pred_left))
    elif gold_left:
        for row in gold_left:
            for col in sorted(pred) or [NONE]:
                add(row, col, 1 / max(len(pred), 1))
    else:
        for col in pred_left:
            for row in sorted(gold) or [NONE]:
                add(row, col, 1 / max(len(gold), 1))
    return cells


def no_line_output(runs: Sequence[ParsedRun], engine: str | None = None) -> bool:
    """True when line-level scoring does not apply: a run has no line output, or its evaluation
    (the combo's `engine`, else the run's own) does not provide line output. One rule for
    aggregate metrics and drill-down."""
    return any(not r.has_lines or not supports_lines(engine or r.engine) for r in runs)


def _score_repeat(aligned, run: ParsedRun, universe: frozenset[str], order: Sequence[str]):
    """Tally presence by code, exact matches and the confusion weight of each aligned turn."""
    tp, fp, fn = dict.fromkeys(order, 0), dict.fromkeys(order, 0), dict.fromkeys(order, 0)
    confusion: dict[str, dict[str, float]] = {}
    exact = 0
    for turn_id, gold in aligned:
        pred = run.turn_codes.get(turn_id, frozenset()) & universe
        exact += gold == pred
        for code in order:
            tp[code] += code in gold and code in pred
            fp[code] += code not in gold and code in pred
            fn[code] += code in gold and code not in pred
        for (row, col), weight in confusion_cells(gold, pred).items():
            confusion.setdefault(row, {}).setdefault(col, 0)
            confusion[row][col] += weight
    prf = {code: precision_recall_f1(tp[code], fp[code], fn[code]) for code in order}
    f1s = [v["f1"] for v in prf.values() if v["f1"] is not None]
    return {"prf": prf, "macro": _mean(f1s), "acc": exact / len(aligned) if aligned else None,
            "confusion": confusion}


def _session_score(aligned, runs: Sequence[ParsedRun], universe, order):
    """Average defined repeat metrics and give each repeat equal weight in confusion counts."""
    reps = [_score_repeat(aligned, r, universe, order) for r in runs]
    prf = {code: {k: _mean([x["prf"][code][k] for x in reps if x["prf"][code][k] is not None])
                  for k in ("p", "r", "f1")} for code in order}
    cells: dict[str, dict[str, float]] = {}
    for x in reps:
        for row, cols in x["confusion"].items():
            for col, n in cols.items():
                cells.setdefault(row, {})[col] = cells.get(row, {}).get(col, 0) + n / len(reps)
    return {"prf": prf, "macro": _mean([x["macro"] for x in reps if x["macro"] is not None]),
            "acc": _mean([x["acc"] for x in reps if x["acc"] is not None]),
            "confusion": cells}


def compute_line_metrics(sessions: Sequence[LineSession], combos: Sequence[str],
                         codes_labeled: Sequence[str],
                         dataset_notes: Sequence[str] = ()) -> LineMetrics:
    """Line metrics over the requested `combos`; `codes_labeled` is the universe of coded labels."""
    out = LineMetrics(codes_labeled=tuple(codes_labeled), dataset_notes=list(dataset_notes))
    labeled = [s for s in sessions if s.human.utterance_codes is not None]
    if not labeled:
        out.missing = MISSING_HUMAN
        return out
    universe, order = frozenset(codes_labeled), tuple(codes_labeled)
    for combo in combos:
        cl = out.combos[combo] = ComboLines()
        runs_of = {s.session_id: [r for r in s.runs.get(combo, ()) if r.status == "ok"]
                   for s in labeled}
        if no_line_output([r for rs in runs_of.values() for r in rs]):
            cl.lane = NO_LINE_OUTPUT
            continue
        scored = [(s, _session_score(aligned(s, universe), runs_of[s.session_id], universe, order))
                  for s in labeled if runs_of[s.session_id]]
        cl.sessions = len(scored)
        cl.repeats = max((len(runs_of[s.session_id]) for s, _ in scored), default=0)
        cl.aligned = sum(len(aligned(s, universe)) for s, _ in scored)
        cl.per_code = {code: {k: _mean([x["prf"][code][k] for _, x in scored
                                        if x["prf"][code][k] is not None]) for k in ("p", "r", "f1")}
                       for code in order}
        cl.macro_f1 = _mean([x["macro"] for _, x in scored if x["macro"] is not None])
        cl.line_accuracy = _mean([x["acc"] for _, x in scored if x["acc"] is not None])
        for _, x in scored:
            for row, cols in x["confusion"].items():
                for col, n in cols.items():
                    cl.confusion.setdefault(row, {})[col] = cl.confusion.get(row, {}).get(col, 0) + n
    return out


def turn_agreement(human_codes: Collection[str], runs: Sequence[ParsedRun], turn_id: str,
                   codes_labeled: Sequence[str]) -> dict[str, Any]:
    """Popup `agree k of r`: repeats whose masked code set on the turn equals the human's."""
    universe = frozenset(codes_labeled)
    gold = frozenset(human_codes) & universe
    k = sum((r.turn_codes.get(turn_id, frozenset()) & universe) == gold for r in runs)
    return {"k": k, "r": len(runs)}


def line_cohort(data) -> tuple[list[str], list[str], list[LineSession]]:
    """Codes any session labels, the selected combos, and sessions paired on all of them."""
    codes = [k for k in COUNT_IDS if any(k in s.human.counts for s in data.sessions)]
    keys = list(data.keys)
    paired = [s for s in data.line_sessions if all(s.runs.get(k) for k in keys)]
    return codes, keys, paired


def line_result(data) -> LineMetrics:
    """Line metrics of the paired cohort (`data` is a CompareData)."""
    codes, active, paired = line_cohort(data)
    return compute_line_metrics(paired, active, codes, data.dataset_notes)


def line_na_reason(result: LineMetrics, line: ComboLines | None) -> str:
    """Explain why a line metric could not give a score."""
    if result.missing:
        return NO_HUMAN_LINE_LABELS
    return (line.lane if line else None) or "no aligned clinician turns"


def _line_rows(metric_id: str, field_name: str, data, combos: Sequence[str]) -> MetricResult:
    """Expose the requested line statistic for each combo with coverage and an unavailable reason."""
    result = data.line_result
    rows = []
    for key in combos:
        line = result.combos.get(key)
        value = None if line is None else getattr(line, field_name)
        reason = line_na_reason(result, line)
        rows.append(Row(metric_id, key, value=value,
                        n=line.sessions if value is not None else 0,
                        repeats=line.repeats if line else 0,
                        na=None if value is not None else {"reason": reason}))
    return MetricResult(rows)


@metric("line_accuracy", better="higher")
def line_accuracy(data, combos: Sequence[str], **opts) -> MetricResult:
    """Share of aligned clinician turns whose code set equals the human's (session-balanced)."""
    return _line_rows("line_accuracy", "line_accuracy", data, combos)


@metric("macro_f1", better="higher")
def macro_f1(data, combos: Sequence[str], **opts) -> MetricResult:
    """Mean of per-code F1 over the labeled codes (session-balanced)."""
    return _line_rows("macro_f1", "macro_f1", data, combos)


@metric("line_detail", better="higher")
def line_detail(data, combos: Sequence[str], **opts) -> MetricResult:
    """Per combo line scores in full: per-code precision/recall/F1, and confusion.

    `value` is line accuracy; the rest rides in `extra`."""
    result = data.line_result
    rows = []
    for key in combos:
        line = result.combos.get(key)
        reason = line_na_reason(result, line)
        value = None if line is None else line.line_accuracy
        extra = {} if line is None else {
            "lane": line.lane, "aligned": line.aligned, "per_code": line.per_code,
            "macro_f1": line.macro_f1, "confusion": line.confusion}
        rows.append(Row("line_detail", key, value=value, n=line.sessions if line else 0,
                        repeats=line.repeats if line else 0,
                        na=None if value is not None else {"reason": reason},
                        extra={**extra, "codes_labeled": list(result.codes_labeled),
                               "missing": result.missing}))
    return MetricResult(rows, notes=list(result.dataset_notes))
