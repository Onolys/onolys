"""The engine's caller-facing names; import them from `onolys_engine`."""

from .constants import LITELLM_LOGGERS, LOG_FIELDS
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
    LLMBadOutput,
    LLMClient,
    LLMConfig,
    LLMRequest,
    MetricsCollector,
    make_client,
)
from .llm.errors import LLMError, LLMRateLimited, LLMTimeout, LLMUnavailable, is_transient
from .models.engine import EngineResult
from .models.report_base import Tip
from .models.result import CodedSpan
from .models.run_info import SttRun
from .presets import PresetInfo, list_presets
from .request import ProgressCb, ProtocolInfo, RunOptions, RunRequest, Stage, StageStatus
from .safe_log import log_event
from .transcript_v1 import Transcript, TranscriptTurn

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
    "LLMRequest",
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
    "is_transient",
    "list_presets",
    "log_event",
    "make_client",
]
