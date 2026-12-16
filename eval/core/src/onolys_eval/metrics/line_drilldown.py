"""Line drill-downs over one eval run: which sessions fall in a confusion cell, and the per-turn
lanes (human vs each combo) with disagreement. Pure: reads a CompareData, no I/O."""
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

from ..constants import LINE_CONTEXT_EXCHANGES, uses_quotes_only
from ..summary.projections import Instance, ParsedRun, TurnView
from .lines import (
    NO_LINE_OUTPUT,
    no_line_output,
    turn_agreement,
)

NO_RESULT = "no result"


def _missing_reason(runs: Sequence[ParsedRun], engine: str) -> str | None:
    """Distinguish an absent run from a run that cannot be scored by transcript turn."""
    if not runs:
        return NO_RESULT
    return NO_LINE_OUTPUT if no_line_output(runs, engine) else None


def instance_snippet(run: ParsedRun, instance: Instance, turn: TurnView | None) -> dict[str, Any]:
    """Return the saved reason and any quote present in the instance's transcript turn."""
    verified = turn is not None and instance.quote in turn.text
    quote_only = uses_quotes_only(run.engine)
    rationale = "" if quote_only else run.rationales[instance.ref]
    return {"quote": instance.quote if verified else None, "quote_verified": verified,
            "rationale": rationale, "withheld": not quote_only and rationale == ""}


def _repeat_reasons(run: ParsedRun, turns: Mapping[str, TurnView],
                    quote_only: bool) -> dict[str, list[dict[str, Any]]]:
    """Group instance snippets by known turn and include rationales when the evaluation supports them."""
    by_turn: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for instance in run.instances:
        turn = turns.get(instance.turn_id)
        if turn is None:
            continue
        snippet = instance_snippet(run, instance, turn)
        entry = {"code": instance.code, "quote": snippet["quote"]}
        if not quote_only:
            entry.update(rationale=snippet["rationale"], withheld=snippet["withheld"])
        by_turn[turn.id].append(entry)
    return by_turn


def session_lanes(human, runs_of: Mapping[str, Sequence[ParsedRun]], engines: Mapping[str, str],
                  keys: Sequence[str], turns: Sequence[TurnView], *, model_codes: bool = False):
    """Per-turn code lanes, model reasons by repeat and per-turn disagreement flags."""
    universe = set(human.counts)
    turns_by_id = {t.id: t for t in turns}
    clinician = {t.id for t in turns if t.is_clinician}
    rows = {row.turn_id: row for row in human.utterance_codes or () if row.turn_id in clinician}
    lanes: dict[str, Any] = {"human": {tid: sorted(set(row.codes) & universe)
                                       for tid, row in rows.items()}}
    disagreement = dict.fromkeys((t.id for t in turns), False)
    for key in keys:
        runs = runs_of.get(key, ())
        engine = engines[key]
        missing = _missing_reason(runs, engine)
        quote_only = uses_quotes_only(engine)
        lane: dict[str, Any] = {"missing": missing,
                                "n": int(bool(runs)), "repeats": len(runs), "turns": {},
                                "reasons": {}, "supports_reasons": not quote_only}
        # Project saved quotes even when this evaluation is excluded from line scoring.
        if missing is None or (quote_only and runs and not no_line_output(runs)):
            by_repeat = [_repeat_reasons(r, turns_by_id, quote_only) for r in runs]
            lane["reasons"] = {tid: [reasons.get(tid, []) for reasons in by_repeat]
                               for tid in turns_by_id}
        if missing is None:
            for t in turns:
                sets = [r.turn_codes.get(t.id, frozenset()) for r in runs]
                lane["turns"][t.id] = [sorted(codes if model_codes else codes & universe)
                                       for codes in sets]
                if t.id in rows and any(codes & universe != set(rows[t.id].codes) & universe for codes in sets):
                    disagreement[t.id] = True
        lanes[key] = lane
    return lanes, disagreement


def turn_lane(human_row, human_counts, runs: Sequence[ParsedRun], engine: str,
              turn_id: str, *, model_codes: bool = False) -> dict[str, Any]:
    """One combo's popup entry for a turn: its code sets per repeat and `agree k of r`."""
    missing = _missing_reason(runs, engine)
    counts = set(human_counts)
    codes = [run.turn_codes.get(turn_id, frozenset()) for run in runs]
    return {"missing": missing,
            "codes": [] if missing else [
                sorted(value if model_codes else value & counts) for value in codes],
            "agree": turn_agreement(human_row.codes, runs, turn_id, counts)
            if human_row and not missing else None}


def line_context(turns: Sequence[TurnView], turn_id: str) -> list[TurnView]:
    """Keep the selected exchange and the nearest complete clinician–client exchanges."""
    starts = [0, *(index for index in range(1, len(turns))
                   if turns[index].is_clinician and not turns[index - 1].is_clinician),
              len(turns)]
    exchanges = [turns[start:end] for start, end in zip(starts[:-1], starts[1:], strict=True)]
    selected = next((index for index, exchange in enumerate(exchanges)
                     if any(turn.id == turn_id for turn in exchange)), None)
    if selected is None:
        return []

    def complete(exchange):
        return exchange[0].is_clinician and not exchange[-1].is_clinician

    before = [exchange for exchange in exchanges[:selected] if complete(exchange)]
    after = [exchange for exchange in exchanges[selected + 1:] if complete(exchange)]
    return [turn for exchange in (*before[-LINE_CONTEXT_EXCHANGES:], exchanges[selected],
                                  *after[:LINE_CONTEXT_EXCHANGES]) for turn in exchange]
