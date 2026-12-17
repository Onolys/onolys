"""Confusion matrices for ordered pairs of saved line-output lanes."""

from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from itertools import product

from onolys_eval.metrics.lines import MULTI, aligned, label, no_line_output
from onolys_eval.metrics.registry import MetricResult, Row, metric

from onolys_eval_backend.compare.data import CompareData
from onolys_eval_backend.constants import HUMAN_LANE


def _pair_counts(row: Counter[str], col: Counter[str], same: bool
                 ) -> Iterator[tuple[tuple[str, str], float]]:
    """Weight each turn equally, comparing each repeat to itself for same-lane pairs."""
    if same:
        total = row.total()
        yield from (((code, code), n / total) for code, n in row.items())
    else:
        total = row.total() * col.total()
        yield from (((a, b), n * m / total) for (a, n), (b, m) in product(row.items(), col.items()))


@metric("line_confusion", better=None)
def line_confusion(data: CompareData, combos: Sequence[str]) -> MetricResult:
    """Compare saved clinician codes, using human-labeled turns and codes for human pairs."""
    engines = {c["combo_key"]: c["engine"] for c in data.combos}
    available = {HUMAN_LANE}
    cells: dict[tuple[str, str], Counter[tuple[str, str]]] = defaultdict(Counter)
    for session in data.line_sessions:
        runs = {key: session.runs[key] for key in combos if session.runs.get(key)
                and not no_line_output(session.runs[key], engines[key])}
        available.update(runs)
        universe = frozenset(session.human.counts)
        gold = dict(aligned(session, universe))
        for turn in session.turns:
            if not turn.is_clinician:
                continue
            codes = {key: [run.turn_codes.get(turn.id, frozenset()) for run in repeats]
                     for key, repeats in runs.items()}
            models = {key: Counter(label(code) or MULTI for code in values)
                      for key, values in codes.items()}
            for row, col in product(models, repeat=2):
                cells[row, col].update(dict(_pair_counts(models[row], models[col], row == col)))
            if turn.id in gold:
                human = Counter({label(gold[turn.id]) or MULTI: 1})
                cells[HUMAN_LANE, HUMAN_LANE].update(dict(_pair_counts(human, human, True)))
                for key, values in codes.items():
                    model = Counter(label(code & universe) or MULTI for code in values)
                    cells[HUMAN_LANE, key].update(dict(_pair_counts(human, model, False)))
                    cells[key, HUMAN_LANE].update(dict(_pair_counts(model, human, False)))
    lanes = [key for key in (HUMAN_LANE, *combos) if key in available]
    rows = []
    for row, col in product(lanes, repeat=2):
        matrix: dict[str, dict[str, float]] = {}
        for (row_code, col_code), count in cells[row, col].items():
            matrix.setdefault(row_code, {})[col_code] = count
        rows.append(Row("line_confusion", row, item=col, extra={"matrix": matrix}))
    return MetricResult(rows)
