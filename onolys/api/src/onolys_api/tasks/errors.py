"""One place that turns any engine exception into one public error code and kind.

`classify(exc, stage) -> Failure(code, kind)`; `to_public(exc, stage="run") ->
(code, retryable)` is a thin wrapper (retryable == kind is transient). The code is an `ErrorCode`
member; its wire string (`.code`) is taken only where it is stored or logged. Kinds: `transient`
(a blip), `permanent_internal` (our fault), `user_file` (the input's fault). Reads only
structured fields (`LLMError.http_status`/`error_type`, via `is_transient`), never exception or
`provider_error` text. Codes are the members of `onolys_api.utils.error_codes.ErrorCode`, which
also holds the user-facing text. Engine failures
(`AllRunsFailed`, `CodePassFailed`, `GlobalsPassFailed`) are matched by the `code` attribute they
inherit from `EngineError`.
`stage="stt"` is the transcription path; a transient provider error stays `upstream_unavailable`
on every attempt (the file is not at fault).
"""

from typing import NamedTuple

from google.api_core import exceptions as gexc
from onolys_engine import (
    EngineError,
    InputError,
    InvalidCodedSpan,
    LLMCreditsExhausted,
    LLMError,
    OutputInvalid,
    RunAborted,
    SessionTooLong,
    is_transient,
)

from onolys_api.external.stt.google_chirp import SttProviderError
from onolys_api.utils.constants import (
    FAILURE_TRANSIENT,
    TASK_FAILURE_STT,
    TASK_RUN,
    FailureKind,
    TaskFailureStage,
)
from onolys_api.utils.error_codes import RETRYABLE_CODES, ErrorCode


class Cancelled(RunAborted):
    """The session was cancelled: stop quietly, answer 200 `cancelled`, write no
    failure. Not a TaskError: it is neither retried nor recorded."""


class Superseded(RunAborted):
    """The run no longer belongs to this delivery's claim."""


class TaskError(Exception):
    """Carries a public code for the delivery runner and is terminal by default.

    `detail` (a message built with the real instance values; never transcript text, filenames,
    emails or raw uids) and `exc` (the underlying exception) are internal: the runner logs them
    together in one event, they are never stored on the session or shown.
    """
    retryable = False

    def __init__(
        self, code: ErrorCode, *, detail: str | None = None, exc: BaseException | None = None
    ) -> None:
        super().__init__(code.code)
        self.code = code
        self.detail = detail
        self.exc = exc


class PermanentError(TaskError):
    """Record `failed` with this public error code; Cloud Tasks gets 2xx."""


class UploadFailedError(PermanentError):
    """The handler already discarded the upload: log it, record no `failed` session."""


class RetryableError(TaskError):
    """upstream_unavailable, timeout, 429: 5xx while an attempt is left."""

    retryable = True


class Failure(NamedTuple):
    """Pairs a safe error code with the category used to decide whether a retry may help."""
    code: ErrorCode
    kind: FailureKind


# AdapterError codes that already are public codes
_ADAPTER_CODES = frozenset({
    *(m for m in ErrorCode if m.code in RETRYABLE_CODES),
    ErrorCode.TRANSCRIPTION_FAILED,
    ErrorCode.NO_SPEECH,
    ErrorCode.SPEAKERS_NOT_SEPARATED,
})

_GOOGLE_TRANSIENT = (
    gexc.TooManyRequests,
    gexc.ServiceUnavailable,
    gexc.InternalServerError,
    gexc.GatewayTimeout,
    gexc.DeadlineExceeded,
    gexc.Aborted,
    gexc.RetryError,
)


def _stt_transient(exc: BaseException) -> bool:
    """Recognize the provider's transient marker and Google errors that can clear on retry."""
    return bool(getattr(exc, "transient", False)) or isinstance(exc, _GOOGLE_TRANSIENT)


def _failure(code: ErrorCode) -> Failure:
    """Pair a public code with its registry category."""
    return Failure(code, code.category)


def to_public(exc: BaseException, stage: TaskFailureStage = TASK_RUN) -> tuple[ErrorCode, bool]:
    """Public error code and whether another attempt may help (the caller applies the attempt
    limit)."""
    f = classify(exc, stage)
    return f.code, f.kind == FAILURE_TRANSIENT


def classify(exc: BaseException, stage: TaskFailureStage = TASK_RUN) -> Failure:
    """Map a task exception to a stable code and failure category without exposing provider text."""
    # Provider failures use stable codes without carrying provider response text.
    from onolys_api.utils.errors import AdapterError

    if isinstance(exc, AdapterError):
        known = ErrorCode.from_code(exc.code)
        return _failure(known if known in _ADAPTER_CODES else ErrorCode.INTERNAL_ERROR)
    if isinstance(exc, OutputInvalid):
        return _failure(ErrorCode.OUTPUT_INVALID)
    if isinstance(exc, (InvalidCodedSpan, SessionTooLong)):
        return _failure(ErrorCode(exc.code))
    if isinstance(exc, InputError):
        # STT setup errors (unknown provider, no project, bad handle, no fixture) are our config
        # bugs, not the user's input
        if stage == TASK_FAILURE_STT:
            return _failure(ErrorCode.INTERNAL_ERROR)
        return _failure(ErrorCode.INVALID_PARAMETERS)
    if stage == TASK_FAILURE_STT:
        if isinstance(exc, SttProviderError):
            if _stt_transient(exc):
                return _failure(ErrorCode.UPSTREAM_UNAVAILABLE)
            return _failure(ErrorCode.TRANSCRIPTION_FAILED)
        if _stt_transient(exc):
            return _failure(ErrorCode.UPSTREAM_UNAVAILABLE)
        if isinstance(exc, gexc.InvalidArgument):
            return _failure(ErrorCode.TRANSCRIPTION_FAILED)
    if isinstance(exc, _GOOGLE_TRANSIENT):  # validate/run read GCS and Firestore: a blip retries
        return _failure(ErrorCode.UPSTREAM_UNAVAILABLE)
    if isinstance(exc, LLMError):
        return _classify_llm(exc)
    if isinstance(exc, TimeoutError):
        return _failure(ErrorCode.DEADLINE_EXCEEDED)
    if isinstance(exc, EngineError):
        # an engine that wrapped a provider failure (AllRunsFailed from LLMUnavailable)
        # keeps it as `__cause__`/`__context__`: classify it like the direct LLM error
        cause = _llm_cause(exc)
        if cause is not None:
            return _classify_llm(cause)
        # CodePassFailed / GlobalsPassFailed / AllRunsFailed without a provider cause
        return _failure(ErrorCode.INTERNAL_ERROR)
    return _failure(ErrorCode.INTERNAL_ERROR)


def _llm_cause(exc: BaseException) -> LLMError | None:
    """Find the first model error in the exception chain, stopping when it loops or ends."""
    seen: set[int] = set()
    cur = exc.__cause__ or exc.__context__
    while cur is not None and id(cur) not in seen:
        if isinstance(cur, LLMError):
            return cur
        seen.add(id(cur))
        cur = cur.__cause__ or cur.__context__
    return None


def _classify_llm(exc: LLMError) -> Failure:
    """Map transient model errors to upstream unavailability, exhausted credits to their own
    permanent code, and all others to an internal error."""
    if isinstance(exc, LLMCreditsExhausted):
        return _failure(ErrorCode.PROVIDER_CREDITS_EXHAUSTED)
    # status/type rules live in the engine `is_transient`; FixtureMiss/LLMBadOutput are permanent
    if is_transient(exc):
        return _failure(ErrorCode.UPSTREAM_UNAVAILABLE)
    return _failure(ErrorCode.INTERNAL_ERROR)
