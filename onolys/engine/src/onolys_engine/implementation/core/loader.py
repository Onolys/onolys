"""Read `pipeline.yaml` into inline runner entries and separately queued steps.

The loader checks that each step exists and its `with` keys match its signature. A coder uses an
allowed (segment, coder) combination, and its steps and batch settings fit that combination;
a tips step's `show` is an integer from 1 to its `keep`.
A missing prompt file or unresolved placeholder fails where it is used."""

import inspect
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from .. import steps  # noqa: F401 - registers the step library
from ..utils.constants import (
    ALLOWED_PIPELINES_DIR,
    DETECT_CLINICIAN_QUEUE,
    DETECT_CLINICIAN_STEP,
    LINE_COMPARISON_MODES,
    MODEL_KINDS,
    PIPELINE_FILE,
    QUEUED_STEP_CONDITIONS,
)
from ..utils.errors import ConfigError
from .allowed_pipelines import AllowedPipeline, load_allowed_pipelines
from .runner import STEPS, Entry, Parallel, Repeat, StepCall
from .state import fresh_run_slots

LineComparison = Literal[*LINE_COMPARISON_MODES]
QueueCondition = Literal[*QUEUED_STEP_CONDITIONS]


@dataclass(frozen=True)
class ResolvedAllowedPipeline:
    """The table row a pipeline matched."""

    match: AllowedPipeline


@dataclass(frozen=True)
class QueuedStep:
    """A runner entry scheduled by a caller when its condition matches."""

    call: StepCall
    when: QueueCondition


@dataclass
class Pipeline:
    """The validated sequence of runner entries and settings for one evaluation."""
    entries: list[Entry]
    protocol: str | None = None
    output_schema: str | None = None
    output_retry: int = 0
    raw: dict[str, Any] = field(default_factory=dict)
    allowed_pipeline: "ResolvedAllowedPipeline | None" = None  # None when the pipeline has no coder
    n_runs: int | None = None  # when set, the evaluation fixes the number of runs
    line_comparison: LineComparison = "none"
    queued_steps: dict[str, QueuedStep] = field(default_factory=dict)


def _step_call(raw: dict) -> StepCall:
    """Resolve a registered name and check its YAML arguments against the callable."""
    name = raw["use"]
    if name not in STEPS:
        raise ConfigError(f"unknown step {name!r}")
    with_ = raw.get("with") or {}
    try:
        inspect.signature(STEPS[name].fn).bind(None, **with_)
    except TypeError as exc:
        raise ConfigError(f"step {name!r}: bad `with`: {exc}") from None
    if "show" in with_:
        show, keep = with_["show"], with_["keep"]
        if type(show) is not int or not 1 <= show <= keep:
            raise ConfigError(f"step {name!r}: `show` must be an integer from 1 to keep ({keep})")
    return StepCall(STEPS[name], with_, raw.get("stage"))


def validate_detection_settings(settings: dict) -> None:
    """Require an explicit model and a supported kind for the detection step."""
    model = settings.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ConfigError(f"step {DETECT_CLINICIAN_STEP!r}: model must be a non-empty string")
    if settings.get("model_kind") not in MODEL_KINDS:
        raise ConfigError(
            f"step {DETECT_CLINICIAN_STEP!r}: model_kind must be one of {MODEL_KINDS}"
        )


def _queued_steps(raw: object) -> dict[str, QueuedStep]:
    """Resolve named queue entries and validate their scheduling options."""
    if not isinstance(raw, dict):
        raise ConfigError("pipeline queued_steps must be a mapping")
    queued = {}
    for name, spec in raw.items():
        if name != DETECT_CLINICIAN_QUEUE:
            raise ConfigError(f"unknown queued step {name!r}")
        if not isinstance(spec, dict) or spec.get("use") != DETECT_CLINICIAN_STEP:
            raise ConfigError(f"queued step {name!r} must use {DETECT_CLINICIAN_STEP!r}")
        unknown = set(spec) - {"use", "when", "with"}
        if unknown:
            raise ConfigError(f"queued step {name!r} has unknown fields {unknown!r}")
        when = spec.get("when", "always")
        if when not in QUEUED_STEP_CONDITIONS:
            raise ConfigError(f"queued step {name!r}: when must be one of {QUEUED_STEP_CONDITIONS}")
        call = _step_call(spec)
        validate_detection_settings(call.with_)
        queued[name] = QueuedStep(call=call, when=when)
    return queued


def _entries(raw_entries: list, folder: Path | None = None) -> list[Entry]:
    """Build pipeline entries, expanding includes such as `input_checks.yaml`."""
    out: list[Entry] = []
    for raw in raw_entries:
        if "include" in raw:
            if folder is None:
                raise ConfigError("`include` needs a pipeline folder")
            block = yaml.safe_load((folder / raw["include"]).read_text(encoding="utf-8"))
            out.extend(_entries(block, folder))
        elif "use" in raw:
            out.append(_step_call(raw))
        elif "parallel" in raw:
            out.append(Parallel([_step_call(b) for b in raw["parallel"]], raw.get("stage")))
        elif "repeat" in raw:
            out.append(Repeat(raw["repeat"], _entries(raw["steps"], folder), raw.get("stage")))
        else:
            raise ConfigError(
                f"pipeline entry needs `use`, `include`, `parallel` or `repeat`: {raw!r}"
            )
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


def coder_call(entries: list[Entry]) -> StepCall | None:
    """The pipeline's coder step call, or None when it has none."""
    return next((c for c in calls_of(entries) if c.step.coder), None)


def _producers(slot: str) -> str:
    """List registered writers for a missing slot in dependency errors."""
    return " or ".join(sorted(s.name for s in STEPS.values() if slot in s.writes))


def _check_needs(
    entries: list[Entry], coder: tuple[StepCall, str] | None = None,
    available: frozenset[str] = frozenset(),
) -> None:
    """Every step's `needs` slots (and the coder's segment slot) must be written by an earlier
    step in its run scope."""
    for entry in entries:
        if isinstance(entry, Repeat):
            _check_needs(entry.body, coder, available.difference(fresh_run_slots()))
            continue
        calls = entry.branches if isinstance(entry, Parallel) else [entry]
        for call in calls:
            needs = call.step.needs | ({coder[1]} if coder and call is coder[0] else set())
            for slot in sorted(needs - available):
                raise ConfigError(f"{_producers(slot)} must run before {call.step.name}")
        available = available.union(*(call.step.writes for call in calls))


def _require_all_runs(entries: list[Entry], coder: StepCall) -> None:
    """In part mode one failed run fails the pipeline: mark each repeat holding the coder."""
    for entry in entries:
        if isinstance(entry, Repeat):
            if coder in calls_of(entry.body):
                entry.require_all_runs = True
            _require_all_runs(entry.body, coder)


SEGMENT_SLOTS = {"volley": "volleys", "parts": "parts"}


def _resolve_allowed_pipeline(
    entries: list[Entry], allowed_pipelines_dir: Path,
) -> ResolvedAllowedPipeline | None:
    """Match the coder and segment mode to `allowed_pipelines.yaml` and check their wiring."""
    calls = calls_of(entries)
    coders = [c for c in calls if c.step.coder]
    if not coders:
        _check_needs(entries)
        return None
    names = [c.step.name for c in calls]
    coder = coders[0]
    if len(coders) > 1:
        raise ConfigError(
            f"more than one coder in the pipeline: {[c.step.name for c in coders]}; a pipeline has one (coder {coder.step.name!r})"  # noqa: E501
        )
    kinds = {c.step.segment for c in calls if c.step.segment}
    segment = "parts" if "parts" in kinds else "volley" if "volley" in kinds else None
    if segment is None:
        raise ConfigError(f"coder {coder.step.name!r} needs a segment step ({_segment_steps()})")
    match = next(
        (
            spec for spec in load_allowed_pipelines(allowed_pipelines_dir)
            if (spec.segment, spec.coder) == (segment, coder.step.name)
        ),
        None,
    )
    if match is None:
        raise ConfigError(
            f"combination not allowed: segment {segment!r}, coder {coder.step.name!r}"
        )
    forbidden_prefix = "llm." if match.model_kind == "classifier" else "jev."
    for name in names:
        if name.startswith(forbidden_prefix):
            raise ConfigError(f"step {name!r} cannot run in a {match.model_kind} pipeline")
    part_mode = match.segment == "parts"
    _check_needs(entries, (coder, SEGMENT_SLOTS[segment]))
    if part_mode:
        _require_all_runs(entries, coder)
    if coder.step.check_with is not None:
        coder.step.check_with(coder.with_, part_mode=part_mode)
    return ResolvedAllowedPipeline(match)


def _segment_steps() -> str:
    """List registered segmenters for the error shown when a coder needs one."""
    return " or ".join(sorted(s.name for s in STEPS.values() if s.segment))


def load_pipeline(folder: Path, allowed_pipelines_dir: Path = ALLOWED_PIPELINES_DIR) -> Pipeline:
    """Load the evaluation's `pipeline.yaml` and validate its step wiring."""
    raw = yaml.safe_load((folder / PIPELINE_FILE).read_text(encoding="utf-8"))
    entries = _entries(raw["steps"], folder)
    if any(c.step.name == DETECT_CLINICIAN_STEP for c in calls_of(entries)):
        raise ConfigError(f"step {DETECT_CLINICIAN_STEP!r} belongs in queued_steps")
    queued_steps = _queued_steps(raw.get("queued_steps", {}))
    protocol = raw.get("protocol")
    if queued_steps and not protocol:
        raise ConfigError("clinician detection requires a protocol")
    n_runs = raw.get("n_runs")
    if n_runs is not None and (type(n_runs) is not int or n_runs < 1):
        raise ConfigError("pipeline n_runs must be a positive integer")
    line_comparison = raw.get("line_comparison", "none")
    if line_comparison not in LINE_COMPARISON_MODES:
        raise ConfigError(f"pipeline line_comparison must be one of {LINE_COMPARISON_MODES}")
    return Pipeline(
        entries=entries,
        protocol=protocol,
        output_schema=raw.get("output_schema"),
        output_retry=raw.get("output_retry", 0),
        raw=raw,
        allowed_pipeline=_resolve_allowed_pipeline(entries, allowed_pipelines_dir),
        n_runs=n_runs,
        line_comparison=line_comparison,
        queued_steps=queued_steps,
    )
