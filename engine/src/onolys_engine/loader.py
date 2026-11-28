"""Read `pipeline.yaml` into runner entries. The only load checks: the step exists, and the
`with` keys fit the step function's signature (none unknown, none missing). Anything else (a
missing prompt file, an unresolved placeholder) fails where it is used."""

import inspect
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import steps  # noqa: F401 - registers the step library
from .constants import PIPELINE_FILE
from .errors import ConfigError
from .runner import STEPS, Entry, Parallel, Repeat, StepCall


@dataclass
class Pipeline:
    entries: list[Entry]
    protocol: str | None = None
    output_schema: str | None = None
    output_retry: int = 0
    raw: dict[str, Any] = field(default_factory=dict)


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


def load_pipeline(folder: Path) -> Pipeline:
    raw = yaml.safe_load((folder / PIPELINE_FILE).read_text(encoding="utf-8"))
    return Pipeline(
        entries=_entries(raw["steps"]),
        protocol=raw.get("protocol"),
        output_schema=raw.get("output_schema"),
        output_retry=raw.get("output_retry", 0),
        raw=raw,
    )
