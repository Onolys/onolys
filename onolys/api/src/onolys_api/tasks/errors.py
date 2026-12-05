"""One place that turns any engine exception into one public error code and kind.

`classify(exc, stage) -> Failure(code, kind)`; `to_public(exc, stage="run") ->
(code, retryable)` is a thin wrapper (retryable == kind is transient). Kinds: `transient` (a blip),
`permanent_internal` (our fault), `user_file` (the input's fault). Reads only structured fields
(`LLMError.http_status`/`error_type`, via `is_transient`), never exception or `provider_error`
text. Codes are existing public codes (`onolys_api.utils.errors.ERROR_CODES`). The user-facing
text comes from `PUBLIC_MESSAGES[code]`. Engine failures
(`AllRunsFailed`, `CodePassFailed`, `GlobalsPassFailed`) are matched by the `code` attribute they
inherit from `EngineError`.
`stage="stt"` is the transcription path; a transient provider error stays `upstream_unavailable`
on every attempt (the file is not at fault).
"""

from typing import NamedTuple

from google.api_core import exceptions as gexc
from onolys_engine import (
    SESSION_TOO_LONG_MESSAGE,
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
    ERROR_CREDITS_EXHAUSTED,
    ERROR_DEADLINE_EXCEEDED,
    ERROR_INTERNAL,
    ERROR_TRANSCRIPTION_FAILED,
    ERROR_UPSTREAM_UNAVAILABLE,
    FAILURE_PERMANENT,
    FAILURE_TRANSIENT,
    FAILURE_USER_FILE,
    RETRYABLE_CODES,
    TASK_FAILURE_STT,
    TASK_RUN,
    FailureKind,
    TaskFailureStage,
)


class Cancelled(RunAborted):
    """The session was cancelled: stop quietly, answer 200 `cancelled`, write no
    failure. Not a TaskError: it is neither retried nor recorded."""


class Superseded(RunAborted):
    """The run no longer belongs to this delivery's claim."""


class TaskError(Exception):
    """Carries a public code for the delivery runner and is terminal by default."""
    retryable = False

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class PermanentError(TaskError):
    """Record `failed` with this public error code; Cloud Tasks gets 2xx."""


class UploadFailedError(PermanentError):
    """The handler already discarded the upload: log it, record no `failed` session."""


class RetryableError(TaskError):
    """upstream_unavailable, timeout, 429: 5xx while an attempt is left."""

    retryable = True


class Failure(NamedTuple):
    """Pairs a safe error code with the category used to decide whether a retry may help."""
    code: str
    kind: FailureKind


PUBLIC_MESSAGES = {
    "output_invalid": "The engine returned an answer that did not match its schema.",
    "invalid_coded_span": (
        "Choose a valid coded_span within the transcript; time spans require timestamps."
    ),
    "session_too_long": SESSION_TOO_LONG_MESSAGE,
    "invalid_parameters": "The request could not be run with this input.",
    ERROR_UPSTREAM_UNAVAILABLE: "A service we depend on is unavailable. Run again shortly.",
    ERROR_DEADLINE_EXCEEDED: "The run took too long. Run again.",
    ERROR_TRANSCRIPTION_FAILED: "The recording could not be transcribed. Upload a different file.",
    "no_speech": "No usable speech was found in the recording.",
    "speakers_not_separated": "The speakers could not be told apart in the recording.",
    "rate_limited": "Too many requests. Try again shortly.",
    ERROR_CREDITS_EXHAUSTED: "Something went wrong on our side. Run again later.",
    "clinician_detection_failed": (
        "We could not tell who spoke as the clinician. Upload again."
    ),
    ERROR_INTERNAL: "Something went wrong on our side. Run again.",
}

# public code -> kind (one table; fills `SessionError.kind` at every write site)
KIND_BY_CODE: dict[str, FailureKind] = {
    ERROR_UPSTREAM_UNAVAILABLE: FAILURE_TRANSIENT,
    ERROR_DEADLINE_EXCEEDED: FAILURE_TRANSIENT,
    "rate_limited": FAILURE_TRANSIENT,
    ERROR_INTERNAL: FAILURE_PERMANENT,
    ERROR_CREDITS_EXHAUSTED: FAILURE_PERMANENT,
    "clinician_detection_failed": FAILURE_PERMANENT,
    "output_invalid": FAILURE_PERMANENT,
    "invalid_coded_span": FAILURE_USER_FILE,
    "session_too_long": FAILURE_USER_FILE,
    "invalid_parameters": FAILURE_USER_FILE,
    ERROR_TRANSCRIPTION_FAILED: FAILURE_PERMANENT,  # STT provider failed: a system failure
    "no_speech": FAILURE_USER_FILE,
    "speakers_not_separated": FAILURE_USER_FILE,
}


def kind_for_code(code: str | None) -> FailureKind:
    """The kind of a stored error code; an unknown or missing code is `permanent_internal`:
    never offer a retry that cannot help."""
    return KIND_BY_CODE.get(code or "", FAILURE_PERMANENT)


# AdapterError codes that already are public codes
_ADAPTER_CODES = frozenset(
    {*RETRYABLE_CODES, ERROR_TRANSCRIPTION_FAILED, "no_speech", "speakers_not_separated"}
)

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


def _failure(code: str) -> Failure:
    """Look up the failure category for a known public code and keep both together."""
    return Failure(code, KIND_BY_CODE[code])


def to_public(exc: BaseException, stage: TaskFailureStage = TASK_RUN) -> tuple[str, bool]:
    """Public error code and whether another attempt may help (the caller applies the attempt
    limit)."""
    f = classify(exc, stage)
    return f.code, f.kind == FAILURE_TRANSIENT


def classify(exc: BaseException, stage: TaskFailureStage = TASK_RUN) -> Failure:
    """Map a task exception to a stable code and failure category without exposing provider text."""
    # Provider failures use stable codes without carrying provider response text.
    from onolys_api.utils.errors import AdapterError

    if isinstance(exc, AdapterError):
        return _failure(exc.code if exc.code in _ADAPTER_CODES else ERROR_INTERNAL)
    if isinstance(exc, OutputInvalid):
        return _failure("output_invalid")
    if isinstance(exc, (InvalidCodedSpan, SessionTooLong)):
        return _failure(exc.code)
    if isinstance(exc, InputError):
        return _failure("invalid_parameters")
    if stage == TASK_FAILURE_STT:
        if isinstance(exc, SttProviderError):
            code = (
                ERROR_UPSTREAM_UNAVAILABLE if _stt_transient(exc) else ERROR_TRANSCRIPTION_FAILED
            )
            return _failure(code)
        if _stt_transient(exc):
            return _failure(ERROR_UPSTREAM_UNAVAILABLE)
        if isinstance(exc, gexc.InvalidArgument):
            return _failure(ERROR_TRANSCRIPTION_FAILED)
    if isinstance(exc, _GOOGLE_TRANSIENT):  # validate/run read GCS and Firestore: a blip retries
        return _failure(ERROR_UPSTREAM_UNAVAILABLE)
    if isinstance(exc, LLMError):
        return _classify_llm(exc)
    if isinstance(exc, TimeoutError):
        return _failure(ERROR_DEADLINE_EXCEEDED)
    if isinstance(exc, EngineError):
        # an engine that wrapped a provider failure (AllRunsFailed from LLMUnavailable)
        # keeps it as `__cause__`/`__context__`: classify it like the direct LLM error
        cause = _llm_cause(exc)
        if cause is not None:
            return _classify_llm(cause)
        # CodePassFailed / GlobalsPassFailed / AllRunsFailed without a provider cause
        return _failure(ERROR_INTERNAL)
    return _failure(ERROR_INTERNAL)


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
        return _failure(ERROR_CREDITS_EXHAUSTED)
    # status/type rules live in the engine `is_transient`; FixtureMiss/LLMBadOutput are permanent
    return _failure(ERROR_UPSTREAM_UNAVAILABLE if is_transient(exc) else ERROR_INTERNAL)
