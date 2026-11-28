"""The names the API and tests import, always as `from onolys_engine import ...`.

`Engine` here is the pipeline engine (`load`, `run`, ...). The package `__init__` still exports
the older engine base class under the same name until one-shot is ported.
"""

from .engine import EngineResult
from .errors import (
    AllRunsFailed,
    ConfigError,
    InputError,
    InvalidCodedSpan,
    OnolysError,
    RunAborted,
    SessionTooLong,
    StepFailed,
)
from .evaluation import Engine
from .llm import FixtureClient, LLMClient, make_client
from .llm.errors import LLMError, LLMRateLimited, LLMTimeout, LLMUnavailable, is_transient
from .models.report_base import Tip
from .models.result import CodedSpan
from .models.run_info import SttRun
from .presets import PresetInfo, list_presets
from .request import ProgressCb, ProtocolInfo, RunOptions, RunRequest, Stage, StageStatus
from .safe_log import LOG_FIELDS
from .transcript import Transcript, TranscriptTurn
from .validated_run import OutputInvalid

__all__ = [
    "AllRunsFailed",
    "CodedSpan",
    "ConfigError",
    "Engine",
    "EngineResult",
    "FixtureClient",
    "InputError",
    "InvalidCodedSpan",
    "LLMClient",
    "LLMError",
    "LLMRateLimited",
    "LLMTimeout",
    "LLMUnavailable",
    "LOG_FIELDS",
    "OnolysError",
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
    "make_client",
]
