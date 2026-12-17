"""Confusion matrices for ordered pairs of saved line-output lanes."""

from collections import defaultdict
from collections.abc import Collection, Iterator, Sequence
from itertools import product

from onolys_eval.metrics.lines import aligned, confusion_cells, no_line_output
from onolys_eval.metrics.registry import MetricResult, Row, metric

from onolys_eval_backend.compare.data import CompareData
from onolys_eval_backend.constants import HUMAN_LANE


def _pair_cells(row: Sequence[Collection[str]], col: Sequence[Collection[str]], same: bool
                ) -> Iterator[tuple[tuple[str, str], float]]:
    """Weight each turn equally, averaging repeat pairs and comparing each repeat to itself for same-lane pairs."""
    pairs = list(zip(row, col, strict=True)) if same else list(product(row, col))
    for gold, pred in pairs:
        for cell, weight in confusion_cells(gold, pred).items():
            yield cell, weight / len(pairs)


@metric("line_confusion", better=None)
def line_confusion(data: CompareData, combos: Sequence[str]) -> MetricResult:
    """Compare saved clinician codes, using human-labeled turns and codes for human pairs."""
    engines = {c["combo_key"]: c["engine"] for c in data.combos}
    available = {HUMAN_LANE}
    cells: dict[tuple[str, str], dict[tuple[str, str], float]] = defaultdict(dict)

    def add(cell: dict[tuple[str, str], float], weights: Iterator[tuple[tuple[str, str], float]]) -> None:
        """Sum one turn's weights into a lane pair's cells."""
        for key, weight in weights:
            cell[key] = cell.get(key, 0) + weight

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
            for row, col in product(codes, repeat=2):
                add(cells[row, col], _pair_cells(codes[row], codes[col], row == col))
            if turn.id in gold:
                human = [gold[turn.id]]
                add(cells[HUMAN_LANE, HUMAN_LANE], _pair_cells(human, human, True))
                for key, values in codes.items():
                    model = [code & universe for code in values]
                    add(cells[HUMAN_LANE, key], _pair_cells(human, model, False))
                    add(cells[key, HUMAN_LANE], _pair_cells(model, human, False))
    lanes = [key for key in (HUMAN_LANE, *combos) if key in available]
    rows = []
    for row, col in product(lanes, repeat=2):
        matrix: dict[str, dict[str, float]] = {}
        for (row_code, col_code), count in cells[row, col].items():
            matrix.setdefault(row_code, {})[col_code] = count
        rows.append(Row("line_confusion", row, item=col, extra={"matrix": matrix}))
    return MetricResult(rows)
