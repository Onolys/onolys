"""The engine's caller-facing names; import them from `onolys_engine`."""

import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Literal

from .constants import (
    EFFORT_ENV,
    LITELLM_LOGGERS,
    LOG_FIELDS,
    MAX_CHANGE_GOAL_CHARS,
    MODEL_ENV,
    PROVIDER_ENV,
)
from .engine import EngineResult
from .errors import (
    AllRunsFailed,
    ConfigError,
    EngineError,
    InputError,
    InvalidCodedSpan,
    OutputInvalid,
    RunAborted,
    SessionTooLong,
    StepFailed,
)
from .llm.prices import CostEstimate, PriceBook, resolve_cost
from .fixtures import fixture_client, fixture_reply, fixture_transcript
from .llm import (
    FixtureClient,
    LLMBadOutput,
    LLMClient,
    LLMConfig,
    MetricsCollector,
    make_client,
)
from .llm.errors import LLMError, LLMRateLimited, LLMTimeout, LLMUnavailable, is_transient
from .llm.models import Model, find_model, load_models, models_path
from .llm.routes import Route, RouteRegistry, load_registry, resolve_preset, route_for_combo
from .presets import PresetInfo, list_presets
from .report.base import Tip
from .request import ProgressCb, ProtocolInfo, RunOptions, RunRequest, Stage, StageStatus
from .safe_log import log_event
from .scoring.counts import merge_codes
from .scoring.formulas import evaluate, label_for
from .scoring.provenance import SttRun
from .scoring.result import CodedSpan, Instance
from .scoring.span import select_turns
from .state import RoleTurn, Volley
from .steps.segment import SegmentParams, build_volleys, segment_params
from .transcript_v1 import Transcript, TranscriptTurn


@dataclass(frozen=True)
class ChangelogEntry:
    """One engine release: its number, date and tagged lines."""

    version: int
    date: str
    lines: list[tuple[Literal["Engine", "Protocol"], str]]


_HEADING = re.compile(r"^## engine-v(\d+) — (\d{4}-\d{2}-\d{2})$")
_LINE = re.compile(r"^- \[(Engine|Protocol)\] (.+)$")


def _CHANGELOG_TEXT() -> str:
    return resources.files("onolys_engine").joinpath("CHANGELOG.md").read_text(encoding="utf-8")


def changelog() -> list[ChangelogEntry]:
    """The shipped engine changelog, newest first."""
    entries: list[ChangelogEntry] = []
    for raw in _CHANGELOG_TEXT().splitlines():
        if m := _HEADING.match(raw):
            entries.append(ChangelogEntry(int(m.group(1)), m.group(2), []))
        elif (m := _LINE.match(raw)) and entries:
            entries[-1].lines.append((m.group(1), m.group(2)))  # type: ignore[arg-type]
    return entries


def engine_version() -> int:
    """The engine version number N (engine-vN), from the newest changelog entry."""
    return changelog()[0].version


def validate_llm_config(
    routes_file: Path, *, provider: str = "", model: str = "", effort: str = ""
) -> None:
    """Check LLM overrides against a routes file before deploying them.

    Loads the routes file (and the `models.yaml` beside its environment folder) the way the
    runtime does, with the given provider, model and effort overrides applied. Raises
    `ConfigError` if the routes or any override is invalid; empty overrides mean none."""
    load_registry(
        routes_file, env={PROVIDER_ENV: provider, MODEL_ENV: model, EFFORT_ENV: effort}
    )


__all__ = [
    "AllRunsFailed",
    "ChangelogEntry",
    "CodedSpan",
    "ConfigError",
    "CostEstimate",
    "EngineError",
    "EngineResult",
    "FixtureClient",
    "InputError",
    "Instance",
    "InvalidCodedSpan",
    "LLMBadOutput",
    "LLMClient",
    "LLMConfig",
    "LLMError",
    "LLMRateLimited",
    "LLMTimeout",
    "LLMUnavailable",
    "LITELLM_LOGGERS",
    "LOG_FIELDS",
    "MAX_CHANGE_GOAL_CHARS",
    "MetricsCollector",
    "Model",
    "OutputInvalid",
    "PresetInfo",
    "PriceBook",
    "ProgressCb",
    "ProtocolInfo",
    "Route",
    "RoleTurn",
    "RouteRegistry",
    "RunAborted",
    "RunOptions",
    "RunRequest",
    "SegmentParams",
    "SessionTooLong",
    "Stage",
    "StageStatus",
    "StepFailed",
    "SttRun",
    "Tip",
    "Transcript",
    "TranscriptTurn",
    "Volley",
    "build_volleys",
    "changelog",
    "engine_version",
    "evaluate",
    "find_model",
    "fixture_client",
    "fixture_reply",
    "fixture_transcript",
    "is_transient",
    "label_for",
    "list_presets",
    "load_models",
    "load_registry",
    "log_event",
    "make_client",
    "merge_codes",
    "models_path",
    "resolve_cost",
    "resolve_preset",
    "route_for_combo",
    "segment_params",
    "select_turns",
    "validate_llm_config",
]
