"""Read `pipeline.yaml` into runner entries. The load checks: the step exists; the `with` keys
fit the step function's signature (none unknown, none missing); a pipeline with a coder uses an
allowed (segment, coder, add-on) combination, and its steps and batch settings fit that combination.
A missing prompt file or unresolved placeholder fails where it is used."""

import inspect
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import steps  # noqa: F401 - registers the step library
from .combos import Combo, addon_path, load_combos
from .constants import CODER_STEPS, COMBOS_DIR, NO_ADDON, PIPELINE_FILE
from .errors import ConfigError
from .runner import STEPS, Entry, Parallel, Repeat, StepCall
from .state import fresh_run_slots
from .steps.llm_code import _batch_settings


@dataclass(frozen=True)
class ResolvedCombo:
    """The table row a pipeline matched, and its add-on text (empty for `none`)."""

    combo: Combo
    addon_text: str
    addon_file: Path | None = None  # the add-on file; None for `none`


@dataclass
class Pipeline:
    entries: list[Entry]
    protocol: str | None = None
    output_schema: str | None = None
    output_retry: int = 0
    raw: dict[str, Any] = field(default_factory=dict)
    combo: "ResolvedCombo | None" = None  # None when the pipeline has no coder
    n_runs: int | None = None  # when set, the evaluation fixes the number of runs


def _step_call(raw: dict) -> StepCall:
    name = raw["use"]
    if name not in STEPS:
        raise ConfigError(f"unknown step {name!r}")
    with_ = raw.get("with") or {}
    try:
        inspect.signature(STEPS[name].fn).bind(None, **with_)
    except TypeError as exc:
        raise ConfigError(f"step {name!r}: bad `with`: {exc}") from None
    return StepCall(STEPS[name], with_, raw.get("stage"))


def _entries(raw_entries: list) -> list[Entry]:
    out: list[Entry] = []
    for raw in raw_entries:
        if "use" in raw:
            out.append(_step_call(raw))
        elif "parallel" in raw:
            out.append(Parallel([_step_call(b) for b in raw["parallel"]], raw.get("stage")))
        elif "repeat" in raw:
            out.append(Repeat(raw["repeat"], _entries(raw["steps"]), raw.get("stage")))
        else:
            raise ConfigError(f"pipeline entry needs `use`, `parallel` or `repeat`: {raw!r}")
    return out


def calls_of(entries: list[Entry]) -> list[StepCall]:
    """Every step call in run order, looking inside `parallel` and `repeat`."""
    out: list[StepCall] = []
    for entry in entries:
        if isinstance(entry, StepCall):
            out.append(entry)
        elif isinstance(entry, Parallel):
            out.extend(entry.branches)
        else:
            out.extend(calls_of(entry.body))
    return out


def _is_coder(name: str) -> bool:
    return name in CODER_STEPS or name.startswith("code.")


def _check_part_inputs(
    entries: list[Entry], available: frozenset[str] = frozenset(),
    repeats: tuple[Repeat, ...] = (),
) -> None:
    """Check part inputs and require every repeated part-coding run to succeed."""
    for entry in entries:
        if isinstance(entry, Repeat):
            _check_part_inputs(
                entry.body, available.difference(fresh_run_slots()), (*repeats, entry),
            )
            continue
        calls = entry.branches if isinstance(entry, Parallel) else [entry]
        for call in calls:
            name = call.step.name
            if name == "segment.parts" and "volleys" not in available:
                raise ConfigError("segment.volleys must run before segment.parts")
            if name in ("llm.code_batches", "code.jev"):
                if "parts" not in available:
                    raise ConfigError(f"segment.parts must run before {name} in part mode")
                for repeat in repeats:
                    repeat.require_all_runs = True
            if name == "jev.rate_globals" and "classifier" not in available:
                raise ConfigError("code.jev must run before jev.rate_globals in the same run scope")
        available = available.union(*(call.step.writes for call in calls))


def _resolve_combo(entries: list[Entry], combos_dir: Path) -> ResolvedCombo | None:
    calls = calls_of(entries)
    coders = [c for c in calls if _is_coder(c.step.name)]
    if not coders:
        return None
    names = [c.step.name for c in calls]
    coder = coders[0]
    if len(coders) > 1:
        raise ConfigError(
            f"more than one coder in the pipeline: {[c.step.name for c in coders]}; "
            f"a pipeline has one (coder {coder.step.name!r})"
        )
    if "segment.parts" in names:
        if "segment.volleys" not in names or names.index("segment.parts") < names.index(
            "segment.volleys"
        ):
            raise ConfigError(
                "segment.parts must come after segment.volleys "
                f"(segment 'parts', coder {coder.step.name!r})"
            )
        segment = "parts"
    elif "segment.volleys" in names:
        segment = "volley"
    else:
        raise ConfigError(
            f"coder {coder.step.name!r} needs a segment step (segment.volleys or segment.parts)"
        )
    addon = coder.with_.get("addon", NO_ADDON)
    rows = [
        c for c in load_combos(combos_dir) if (c.segment, c.coder) == (segment, coder.step.name)
    ]
    match = next((c for c in rows if c.addon == addon), None)
    if match is None:
        allowed = [c.addon for c in rows] or "none (no row for this pair)"
        raise ConfigError(
            f"combination not allowed: segment {segment!r}, coder {coder.step.name!r}, "
            f"add-on {addon!r}; allowed add-ons for this pair: {allowed}"
        )
    forbidden_prefix = "llm." if match.model_kind == "classifier" else "jev."
    for name in names:
        if name.startswith(forbidden_prefix):
            raise ConfigError(f"step {name!r} cannot run in a {match.model_kind} pipeline")
    part_mode = match.segment == "parts"
    if part_mode:
        _check_part_inputs(entries)
    if match.coder == "llm.code_batches":
        _batch_settings(
            coder.with_["batch"], part_mode=part_mode,
            max_drop_rate=coder.with_.get("max_drop_rate", ...),
            on_bad_output=coder.with_.get("on_bad_output", "halve"),
        )
    if addon == NO_ADDON:
        return ResolvedCombo(match, "")
    path = addon_path(addon, combos_dir)
    return ResolvedCombo(match, path.read_text(encoding="utf-8"), path)


def load_pipeline(folder: Path, combos_dir: Path = COMBOS_DIR) -> Pipeline:
    raw = yaml.safe_load((folder / PIPELINE_FILE).read_text(encoding="utf-8"))
    entries = _entries(raw["steps"])
    n_runs = raw.get("n_runs")
    if n_runs is not None and (type(n_runs) is not int or n_runs < 1):
        raise ConfigError("pipeline n_runs must be a positive integer")
    return Pipeline(
        entries=entries,
        protocol=raw.get("protocol"),
        output_schema=raw.get("output_schema"),
        output_retry=raw.get("output_retry", 0),
        raw=raw,
        combo=_resolve_combo(entries, combos_dir),
        n_runs=n_runs,
    )
