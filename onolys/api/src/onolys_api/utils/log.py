"""Structured API logs with content filtered by default.

Cloud Logging's `StructuredLogHandler` (google-cloud-logging) writes one JSON object per line on
stderr: Cloud Logging reads `severity` and `message` and exposes the rest as `jsonPayload.*` (the
prod alert filters on `jsonPayload.status="failed"`, the runbook on `jsonPayload.request_id`).

`PhiFilter` (a `logging.Filter` on that handler) is the PHI gate: a record's `fields` keep only
`ALLOWED_FIELDS` names (the engine's `LOG_FIELDS` plus `API_FIELDS`; text-like names always drop),
string values are capped, and the bound log ids ride along. Values are ids, codes and numbers only.
The explicitly enabled staging model-failure event can also carry chunks of the rejected reply.
"""

import contextlib
import hashlib
import hmac
import logging
import os
import re
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from contextvars import ContextVar, Token
from types import MappingProxyType
from typing import Any

from google.cloud.logging_v2.handlers import StructuredLogHandler
from onolys_engine import LITELLM_LOGGERS, LOG_FIELDS, model_failure_logging_enabled
from starlette.requests import HTTPConnection

from onolys_api.utils.config import Settings
from onolys_api.utils.constants import FIELD_CAPS, MAX_MESSAGE_CHARS, MAX_VALUE_CHARS
from onolys_api.utils.error_codes import ErrorCode

API_FIELDS = frozenset({
    "uid_hash", "session_id", "run_id", "step", "status", "attempt", "duration_ms",
    "error_code", "exc_class", "request_id", "code_version",
    "method", "route", "stt_operation", "poll_n", "elapsed_s", "outcome",
    "email_kind", "provider_status", "from_state", "counted", "reason",
    # STT, voice and rating
    "audio_ms", "stt_provider", "stt_model", "job_id",
    "voice_provider", "voice_model", "voice", "frames",
    "final", "issues", "no_rating",
    "flag", "kind", "reservation_month", "detail",
    # interview audio check and version fields
    "interview_id", "uploaded_s", "relay_s", "diff_s", "threshold_s", "result",
    "revision", "relay_version", "relay_revision", "web_version", "user_agent", "recorder_mime",
    "audio_engine", "audio_format", "audio_codec", "audio_streams",
})  # fmt: skip
ALLOWED_FIELDS = LOG_FIELDS | API_FIELDS

LogException = BaseException | type[BaseException] | str

log = logging.getLogger("onolys_api.events")
_state = {"key": b"", "code_version": "dev"}
_lock = threading.Lock()


# ---- bound log ids (session, run, step, request, client version) ----

CONTEXT_KEYS = ("session_id", "run_id", "step", "request_id", "client_version", "eval_run_id")
_NONE: Mapping[str, str | None] = MappingProxyType({})
_ids: ContextVar[Mapping[str, str | None]] = ContextVar("log_ids", default=_NONE)


def bind(**ids: str | None) -> Token:
    """Set the given ids; return a token for `reset`. Omitted ids are untouched."""
    unknown = set(ids) - set(CONTEXT_KEYS)
    if unknown:
        raise ValueError(f"unknown log context keys: {sorted(unknown)}")
    return _ids.set({**_ids.get(), **ids})


def reset(token: Token) -> None:
    """Restore the ids that were current before the matching `bind`."""
    _ids.reset(token)


@contextlib.contextmanager
def log_context(**ids: str | None) -> Iterator[None]:
    """Merge `ids` over the current values for the duration of the block."""
    token = bind(**ids)
    try:
        yield
    finally:
        reset(token)


def snapshot() -> dict[str, Any]:
    """Current non-None ids."""
    return {k: v for k, v in _ids.get().items() if v is not None}


def make_handler(code_version: str = "dev") -> logging.Handler:
    """Send structured records through the API field allowlist and add bound request IDs."""
    return make_structured_handler(
        PhiFilter(code_version, allowed_fields=ALLOWED_FIELDS, context=snapshot)
    )


def configure(settings: Settings) -> None:
    """Set the HMAC key and code version, and attach the stderr handler once."""
    guard_uvicorn_exceptions()
    with _lock:
        _state["key"] = settings.uid_hmac_key.encode()
        _state["code_version"] = settings.git_sha
    install_handler(make_handler(settings.git_sha))


def uid_hash(uid: str) -> str:
    """Keyed HMAC-SHA256 of the uid (first 16 hex chars): correlates a user, reveals nothing."""
    return hmac.new(_state["key"], uid.encode(), hashlib.sha256).hexdigest()[:16]


def emit(
    event: str, level: int = logging.INFO, *, exc: LogException | None = None, **fields
) -> None:
    """Log an API event with the current code version and an optional exception class."""
    if fields.get("code_version") is None:
        fields["code_version"] = _state["code_version"]
    emit_event(log, event, level, fields, exc=exc)


def unwrap_exception(error: BaseException) -> BaseException:
    """Select an explicit cause or the exception hidden by `raise ... from None`."""
    cause = error.__cause__
    if cause is None and error.__suppress_context__:
        cause = error.__context__
    return cause or error


def failed(
    event: str, *, session_id, step, error_code, exc: LogException, request_id=None, run_id=None,
    detail=None,
) -> None:
    """The one `status=failed` line of a failed step or run (the alert and runbook match it)."""
    emit(
        event, logging.ERROR, status="failed", session_id=session_id, run_id=run_id, step=step,
        error_code=error_code, exc=exc, request_id=request_id, detail=detail,
    )  # fmt: skip


_ID_PARAMS = ("id", "sid", "iid", "interview_id")
_RESOURCE_ID = re.compile(r"^[0-9a-f]{32}$")


async def bind_session(conn: HTTPConnection) -> None:
    """Router dependency: bind the `{id}` path param (session or interview id) as `session_id`.

    Async on purpose: a sync dependency runs in a threadpool copy of the context and its set
    would be lost. Only well-formed resource ids are bound; the request-scoped middleware resets
    the context when the request ends.
    """
    for name in _ID_PARAMS:
        value = conn.path_params.get(name)
        if isinstance(value, str) and _RESOURCE_ID.match(value):
            bind(session_id=value)
            return


# ---- shared structured log handling ----

_BLOCKED_PARTS = ("text", "body", "transcript", "excerpt", "message")
FIRST_PARTY_PREFIXES = ("onolys",)
_HANDLER_MARK = "_onolys_json"
_PROPAGATING = ("onolys_engine", "onolys_api.events", "httpx", *LITELLM_LOGGERS)


def emit_event(
    logger: logging.Logger,
    event: str,
    level: int,
    fields: Mapping[str, Any],
    *,
    exc: LogException | None = None,
) -> None:
    """Keep only the exception class before passing an event to Python logging."""
    if "exc_info" in fields or "exc_class" in fields:
        raise TypeError("Pass exceptions through exc")
    kept = {name: value for name, value in fields.items() if value is not None}
    if isinstance(exc, str):
        kept["exc_class"] = exc
    elif isinstance(exc, type):
        kept["exc_class"] = exc.__name__
    elif exc is not None:
        kept["exc_class"] = type(exc).__name__
    logger.log(level, "%s", event, extra={"fields": kept}, stacklevel=2)


def _blocked(name: str) -> bool:
    """Identify field names likely to carry sensitive text while allowing byte counts."""
    # body_bytes is a size, not content
    return name != "body_bytes" and any(p in name for p in _BLOCKED_PARTS)


def clean_value(name: str, value):
    """Numbers/bools as is; an `ErrorCode` as its wire string; everything else a string capped
    per field (default MAX_VALUE_CHARS)."""
    if isinstance(value, bool | int | float):
        return value
    if isinstance(value, ErrorCode):
        value = value.code
    return str(value)[: FIELD_CAPS.get(name, MAX_VALUE_CHARS)]


def _one_line(text: str) -> str:
    """Collapse whitespace and cap the message length for structured logging."""
    return " ".join(str(text).split())[:MAX_MESSAGE_CHARS]


class FirstPartyInfoFilter(logging.Filter):
    """Third-party records need WARNING+; our own loggers (``onolys*``) pass at INFO.

    Keeps library chatter (``google_genai.*``, ``httpx`` request URLs) out of the logs.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Admit all first-party records and require warnings or higher from libraries."""
        return record.levelno >= logging.WARNING or record.name.startswith(FIRST_PARTY_PREFIXES)


class NoExceptionDetail(logging.Filter):
    """Reduce a record carrying an exception to its class name.

    The message and args of a plain record may embed exception text or PHI (a FastAPI
    ResponseValidationError embeds the offending ``input``), so the whole message is replaced, not
    just the traceback. A structured event (``record.fields``) has a fixed event name as its
    message, so it keeps its name and fields and only loses the exception.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        """Replace exception messages, arguments and traces with the exception class name."""
        exc = record.exc_info
        if exc or record.exc_text:
            name = exc[0].__name__ if exc and exc[0] else "Exception"
            if not isinstance(getattr(record, "fields", None), Mapping):
                record.msg = f"Exception {name} (details suppressed)"
                record.args = None
            record.exc_info = record.exc_text = None
            record.stack_info = None
            record._suppressed_exc_class = name
        return True


class PhiFilter(logging.Filter):
    """Build the record's `json_fields` (what `StructuredLogHandler` merges into the payload).

    ``{event|logger, <bound ids>, <allowlisted fields>, code_version, revision}``; the message is
    one line, capped. Records from ``log_event`` / ``emit`` carry ``record.fields``; any other
    record (third party or plain) gets ``logger`` instead of ``event``. Exceptions are reduced to
    their class name (``exc_class``). With ``event_loggers`` set, only structured events from
    those loggers retain their messages and fields. Drop Cloud Logging extras that can include
    sensitive request details. Safe to run twice on one record.
    """

    def __init__(
        self,
        code_version: str,
        *,
        allowed_fields: frozenset[str],
        context: Callable[[], dict] | None = None,
        event_loggers: tuple[str, ...] | None = None,
    ) -> None:
        super().__init__()
        self.code_version = code_version
        self.allowed_fields = allowed_fields
        self.context = context
        self.event_loggers = event_loggers

    def filter(self, record: logging.LogRecord) -> bool:
        """Reject mapping messages and attach sanitized fields for Cloud Logging."""
        if isinstance(record.msg, Mapping):  # a dict message would bypass the allowlist
            return False
        fields = getattr(record, "fields", None)
        if self.event_loggers is not None:
            if not isinstance(fields, Mapping) or not record.name.startswith(self.event_loggers):
                fields = None
            record.stack_info = None
            # The Cloud Logging filter runs after this one and would serialize these extras.
            record.labels = record.http_request = {}
            record.trace = record.span_id = None
            record.trace_sampled = False
        exc_class = getattr(record, "_suppressed_exc_class", None)
        is_event = fields is not None
        if self.event_loggers is not None and not is_event:
            msg = "Unstructured log message (details suppressed)"
        else:
            msg = _one_line(record.getMessage())
        out = {"event": msg} if is_event else {"logger": record.name}
        if msg.startswith("{"):  # the handler would parse a JSON-looking message into keys
            msg = f"- {msg}"
        record.msg, record.args = msg, None
        extra = {
            key: clean_value(key, value)
            for key, value in (fields or {}).items()
            if key in self.allowed_fields and not _blocked(key)
        }
        if self.context is not None:
            if not hasattr(record, "ctx"):
                record.ctx = self.context()
            extra = {**record.ctx, **extra}
        if exc_class:
            extra.setdefault("exc_class", exc_class)
        elif record.exc_info or record.exc_text:  # record that skipped NoExceptionDetail
            exc = record.exc_info[0] if record.exc_info else None
            extra.setdefault("exc_class", exc.__name__ if exc else "Exception")
        extra = {k: v for k, v in extra.items() if v is not None}
        extra.setdefault("code_version", self.code_version)
        if revision := os.environ.get("K_REVISION"):
            extra.setdefault("revision", revision)
        if (
            record.name == "onolys_engine.model_failure"
            and msg == "model_output_failed"
            and model_failure_logging_enabled()
        ):
            extra = {**snapshot(), **extra}
            if isinstance(output := getattr(record, "failed_model_output", None), str):
                extra["model_output"] = output
        record.json_fields = {**out, **extra}
        return True


class _StderrHandler(StructuredLogHandler):
    """`StructuredLogHandler` writing to whatever sys.stderr is at emit time (survives swaps)."""

    def __init__(self) -> None:
        super().__init__(stream=sys.stderr)

    @property
    def stream(self):
        """Resolve the current stderr so output follows stream swaps."""
        return sys.stderr

    @stream.setter
    def stream(self, _value) -> None:
        """Keep stderr dynamic when the base handler assigns a stream."""
        pass


def make_structured_handler(privacy_filter: PhiFilter) -> logging.Handler:
    """Install record sanitizers ahead of Cloud Logging's own filter."""
    h = _StderrHandler()
    # Sanitize records before StructuredLogHandler's CloudLoggingFilter reads their extras.
    h.filters[:0] = [FirstPartyInfoFilter(), NoExceptionDetail(), privacy_filter]
    return h


def install_handler(handler: logging.Handler, *, route_uvicorn: bool = False) -> None:
    """Install the one handler on root; route engine, events, LiteLLM and httpx through it."""
    root = logging.getLogger()
    for h in [h for h in root.handlers if getattr(h, _HANDLER_MARK, False)]:
        root.removeHandler(h)
    setattr(handler, _HANDLER_MARK, True)
    handler.setLevel(logging.INFO)
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    for name in _PROPAGATING:
        lg = logging.getLogger(name)
        if name in LITELLM_LOGGERS:
            for h in list(lg.handlers):
                lg.removeHandler(h)
        lg.propagate = True
    for name in (*LITELLM_LOGGERS, "httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.getLogger("onolys_api.events").setLevel(logging.INFO)
    if route_uvicorn:
        # Uvicorn normally has its own stderr and access-log handlers.
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "uvicorn.asgi"):
            logger = logging.getLogger(name)
            for existing in list(logger.handlers):
                logger.removeHandler(existing)
            logger.propagate = True
    os.environ.pop("LITELLM_LOG", None)  # litellm reads it on import and would add stderr handlers


def guard_uvicorn_exceptions() -> None:
    """uvicorn's loggers keep their own handlers (no propagation to root), so give them the
    same exception rule the handler applies to everything else."""
    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        if not any(isinstance(f, NoExceptionDetail) for f in lg.filters):
            lg.addFilter(NoExceptionDetail())
