"""The engine's caller-facing names; import them from `onolys_engine`."""

from .config import locate_config_file
from .constants import (
    DEFAULT_PRESET_ENV,
    EFFORTS,
    LITELLM_LOGGERS,
    LOG_FIELDS,
    PROVIDER_ERROR_MAX_CHARS,
)
from .context import RunContext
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
from .llm import (
    FixtureClient,
    LiteLLMClient,
    LLMBadOutput,
    LLMClient,
    LLMConfig,
    LLMRequest,
    Message,
    MetricsCollector,
    Usage,
    make_client,
)
from .llm.errors import (
    FixtureMiss,
    LLMError,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
    is_transient,
)
from .llm.models import load_models, models_path
from .llm.quiet import quiet_litellm
from .llm.routes import (
    Route,
    RouteRegistry,
    allowed_presets,
    combo_routes,
    default_preset_name,
    load_registry,
    resolve_preset,
)
from .models.engine import EngineResult, RunInfo
from .models.report_base import Tip
from .models.result import CodedSpan
from .models.run_info import SttRun
from .presets import PresetInfo, list_presets
from .request import ProgressCb, ProtocolInfo, RunOptions, RunRequest, Stage, StageStatus
from .safe_log import log_event
from .spans import apply_coded_span
from .transcript import Transcript, TranscriptTurn
from .validate import ValidationIssue, validate_output

__all__ = [
    "AllRunsFailed",
    "CodedSpan",
    "ConfigError",
    "DEFAULT_PRESET_ENV",
    "EFFORTS",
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
    "EngineError",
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
    "validate_output",
]
