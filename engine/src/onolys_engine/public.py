"""The engine's caller-facing names; import them from `onolys_engine`."""

from pathlib import Path

from .constants import EFFORT_ENV, LITELLM_LOGGERS, LOG_FIELDS, MODEL_ENV, PROVIDER_ENV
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
from .llm.routes import load_registry
from .presets import PresetInfo, list_presets
from .report.base import Tip
from .request import ProgressCb, ProtocolInfo, RunOptions, RunRequest, Stage, StageStatus
from .safe_log import log_event
from .scoring.provenance import SttRun
from .scoring.result import CodedSpan
from .transcript_v1 import Transcript, TranscriptTurn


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
    "CodedSpan",
    "ConfigError",
    "EngineError",
    "EngineResult",
    "FixtureClient",
    "InputError",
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
    "MetricsCollector",
    "OutputInvalid",
    "PresetInfo",
    "ProgressCb",
    "ProtocolInfo",
    "RunAborted",
    "RunOptions",
    "RunRequest",
    "SessionTooLong",
    "Stage",
    "StageStatus",
    "StepFailed",
    "SttRun",
    "Tip",
    "Transcript",
    "TranscriptTurn",
    "fixture_client",
    "fixture_reply",
    "fixture_transcript",
    "is_transient",
    "list_presets",
    "log_event",
    "make_client",
    "validate_llm_config",
]
