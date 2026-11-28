"""The names the API and tests import, always as `from onolys_engine import ...`.

`Engine` here is the pipeline engine (`load`, `run`, ...). The package `__init__` still exports
the older engine base class under the same name until miti and one-shot are ported.
"""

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
from .llm import LLMClient, make_client
from .llm.errors import LLMError, LLMRateLimited, LLMTimeout, LLMUnavailable, is_transient
from .presets import PresetInfo, list_presets
from .request import CodedSpan, ProgressCallback, ProtocolInfo, RunOptions, RunRequest
from .safe_log import LOG_FIELDS
from .transcript import Transcript
from .validated_run import OutputInvalid

__all__ = [
    "AllRunsFailed",
    "CodedSpan",
    "ConfigError",
    "Engine",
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
    "ProgressCallback",
    "ProtocolInfo",
    "RunAborted",
    "RunOptions",
    "RunRequest",
    "SessionTooLong",
    "StepFailed",
    "Transcript",
    "is_transient",
    "list_presets",
    "make_client",
]
