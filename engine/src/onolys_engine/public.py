"""The engine's caller-facing names; import them from `onolys_engine`.

Beyond the named public types, `combo_routes`, `load_models`, `models_path`, `EFFORTS` and
`resolve_preset` serve the api's eval-only route override; they are removed with eval mode.
"""

from .constants import EFFORTS, LOG_FIELDS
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
    MetricsCollector,
    make_client,
)
from .llm.errors import LLMError, LLMRateLimited, LLMTimeout, LLMUnavailable, is_transient
from .llm.models import load_models, models_path
from .llm.routes import combo_routes, resolve_preset
from .models.engine import EngineResult
from .models.report_base import Tip
from .models.result import CodedSpan
from .models.run_info import SttRun
from .presets import PresetInfo, list_presets
from .request import ProgressCb, ProtocolInfo, RunOptions, RunRequest, Stage, StageStatus
from .safe_log import log_event
from .transcript import Transcript, TranscriptTurn

__all__ = [
    "AllRunsFailed",
    "CodedSpan",
    "ConfigError",
    "EFFORTS",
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
    "combo_routes",
    "is_transient",
    "list_presets",
    "load_models",
    "log_event",
    "make_client",
    "models_path",
    "resolve_preset",
]
