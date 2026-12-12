"""The engine's caller-facing names; import them from `onolys_engine`."""

import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Literal

from .implementation.core.clinician_detection import ClinicianDetection
from .implementation.core.engine import EngineResult
from .implementation.core.fixtures import fixture_client, fixture_reply, fixture_transcript
from .implementation.core.presets import PresetInfo, list_presets
from .implementation.core.request import ProgressCb, RunOptions, RunRequest, Stage
from .implementation.core.spans import check_coded_span
from .implementation.core.transcript_v1 import Transcript, TranscriptTurn
from .implementation.llm import (
    FixtureClient,
    LLMBadOutput,
    LLMConfig,
    MetricsCollector,
    make_client,
    make_model_client,
)
from .implementation.llm.errors import (
    LLMCreditsExhausted,
    LLMError,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
    is_transient,
)
from .implementation.llm.models import Model
from .implementation.llm.prices import CostEstimate, PriceBook, resolve_cost
from .implementation.llm.routes import Route, RouteRegistry, load_registry
from .implementation.report.base import Tip
from .implementation.scoring.provenance import SttRun
from .implementation.scoring.result import CodedSpan, Instance
from .implementation.utils.constants import (
    CLINICIAN_DETECTION_PIPELINE,
    EFFORT_ENV,
    LITELLM_LOGGERS,
    LOG_FIELDS,
    MAX_CHANGE_GOAL_CHARS,
    MITI_MAX_CODED_MINUTES,
    MODEL_ENV,
    MODEL_KINDS,
    PROVIDER_ENV,
    SESSION_TOO_LONG_MESSAGE,
    TRANSCRIPT_MAX_TURN_CHARS,
    TRANSCRIPT_MAX_TURNS,
)
from .implementation.utils.errors import (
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
from .implementation.utils.safe_log import log_event, model_failure_logging_enabled


@dataclass(frozen=True)
class ChangelogEntry:
    """One engine release: its number, date and tagged lines."""

    version: int
    date: str
    lines: list[tuple[Literal["Engine", "Protocol"], str]]


_HEADING = re.compile(r"^## engine-v(\d+) — (\d{4}-\d{2}-\d{2})$")
_LINE = re.compile(r"^- \[(Engine|Protocol)\] (.+)$")


def _changelog_text() -> str:
    """Read the shipped release notes through Python package resources."""
    return resources.files("onolys_engine").joinpath("CHANGELOG.md").read_text(encoding="utf-8")


def changelog() -> list[ChangelogEntry]:
    """The shipped engine changelog, newest first."""
    entries: list[ChangelogEntry] = []
    for raw in _changelog_text().splitlines():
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
    "CLINICIAN_DETECTION_PIPELINE",
    "ChangelogEntry",
    "ClinicianDetection",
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
    "LLMConfig",
    "LLMCreditsExhausted",
    "LLMError",
    "LLMRateLimited",
    "LLMTimeout",
    "LLMUnavailable",
    "LITELLM_LOGGERS",
    "LOG_FIELDS",
    "model_failure_logging_enabled",
    "MAX_CHANGE_GOAL_CHARS",
    "MITI_MAX_CODED_MINUTES",
    "MODEL_KINDS",
    "MetricsCollector",
    "Model",
    "OutputInvalid",
    "PresetInfo",
    "PriceBook",
    "ProgressCb",
    "Route",
    "RouteRegistry",
    "RunAborted",
    "RunOptions",
    "RunRequest",
    "SESSION_TOO_LONG_MESSAGE",
    "TRANSCRIPT_MAX_TURN_CHARS",
    "TRANSCRIPT_MAX_TURNS",
    "SessionTooLong",
    "Stage",
    "StepFailed",
    "SttRun",
    "Tip",
    "Transcript",
    "TranscriptTurn",
    "changelog",
    "check_coded_span",
    "engine_version",
    "fixture_client",
    "fixture_reply",
    "fixture_transcript",
    "is_transient",
    "list_presets",
    "log_event",
    "make_client",
    "make_model_client",
    "resolve_cost",
    "validate_llm_config",
]
