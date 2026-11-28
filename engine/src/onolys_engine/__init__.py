"""Onolys evaluation engine.

The API imports only from `onolys_engine` (an import-linter contract rejects
`onolys_engine.<submodule>` from the API). `public.py` holds the final surface and this list is
that surface plus what the API and the one-shot engine still use until one-shot is ported and the
old `Engine` base class (`onolys_engine.engine.Engine`, subclassed by one-shot) goes away: the
names marked `legacy` below.
"""

from .config import locate_config_file  # legacy: used by the API's STT config
from .context import RunContext  # legacy: one-shot run context
from .engine import RunInfo, RunUsage  # legacy
from .llm import (
    LiteLLMClient,
    LLMBadOutput,
    LLMConfig,
    LLMRequest,
    Message,
    MetricsCollector,
    Usage,
)
from .llm.errors import FixtureMiss
from .llm.models import EFFORTS, load_models, models_path
from .llm.quiet import LITELLM_LOGGERS, quiet_litellm
from .llm.routes import (
    DEFAULT_PRESET_ENV,
    Route,
    RouteRegistry,
    allowed_presets,
    combo_routes,
    default_preset_name,
    load_registry,
    resolve_preset,
)
from .public import (
    LOG_FIELDS,
    AllRunsFailed,
    CodedSpan,
    ConfigError,
    Engine,
    EngineResult,
    FixtureClient,
    InputError,
    InvalidCodedSpan,
    LLMClient,
    LLMError,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
    OnolysError,
    OutputInvalid,
    PresetInfo,
    ProgressCb,
    ProtocolInfo,
    RunAborted,
    RunOptions,
    RunRequest,
    SessionTooLong,
    Stage,
    StageStatus,
    StepFailed,
    SttRun,
    Tip,
    Transcript,
    TranscriptTurn,
    is_transient,
    list_presets,
    make_client,
)
from .safe_log import PROVIDER_ERROR_MAX_CHARS, log_event
from .spans import apply_coded_span  # legacy: the API's stub evaluation
from .validate import ValidationIssue, validate_output  # legacy
from .validated_run import run_validated  # legacy: one-shot validation wrapper

__all__ = [
    "AllRunsFailed",
    "CodedSpan",
    "ConfigError",
    "DEFAULT_PRESET_ENV",
    "EFFORTS",
    "Engine",
    "EngineResult",
    "FixtureClient",
    "FixtureMiss",
    "InputError",
    "InvalidCodedSpan",
    "LITELLM_LOGGERS",
    "LLMBadOutput",
    "LLMClient",
    "LLMConfig",
    "LLMError",
    "LLMRateLimited",
    "LLMRequest",
    "LLMTimeout",
    "LLMUnavailable",
    "LOG_FIELDS",
    "LiteLLMClient",
    "Message",
    "MetricsCollector",
    "OnolysError",
    "OutputInvalid",
    "PROVIDER_ERROR_MAX_CHARS",
    "PresetInfo",
    "ProgressCb",
    "ProtocolInfo",
    "Route",
    "RouteRegistry",
    "RunAborted",
    "RunContext",
    "RunInfo",
    "RunOptions",
    "RunRequest",
    "RunUsage",
    "SessionTooLong",
    "Stage",
    "StageStatus",
    "StepFailed",
    "SttRun",
    "Tip",
    "Transcript",
    "TranscriptTurn",
    "Usage",
    "ValidationIssue",
    "allowed_presets",
    "apply_coded_span",
    "combo_routes",
    "default_preset_name",
    "is_transient",
    "list_presets",
    "load_models",
    "load_registry",
    "locate_config_file",
    "log_event",
    "make_client",
    "models_path",
    "quiet_litellm",
    "resolve_preset",
    "run_validated",
    "validate_output",
]
