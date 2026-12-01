"""Shared privacy filters and structured stderr logging for product and eval services."""

import logging
import os
import sys
from collections.abc import Callable, Mapping

from google.cloud.logging_v2.handlers import StructuredLogHandler
from onolys_engine import LITELLM_LOGGERS

from onolys_api.constants import FIELD_CAPS, MAX_MESSAGE_CHARS, MAX_VALUE_CHARS

_BLOCKED_PARTS = ("text", "body", "transcript", "excerpt", "message")
FIRST_PARTY_PREFIXES = ("onolys",)
_HANDLER_MARK = "_onolys_json"
_PER_LOGGER_MARKS = ("_miti", "_onolys")
_PROPAGATING = ("onolys_engine", "onolys_api.events", "httpx", *LITELLM_LOGGERS)


def _blocked(name: str) -> bool:
    # body_bytes is a size, not content
    return name != "body_bytes" and any(p in name for p in _BLOCKED_PARTS)


def clean_value(name: str, value):
    """Numbers/bools as is; everything else a string capped per field (default MAX_VALUE_CHARS)."""
    if isinstance(value, bool | int | float):
        return value
    return str(value)[: FIELD_CAPS.get(name, MAX_VALUE_CHARS)]


def _one_line(text: str) -> str:
    return " ".join(str(text).split())[:MAX_MESSAGE_CHARS]


class FirstPartyInfoFilter(logging.Filter):
    """Third-party records need WARNING+; our own loggers (``onolys*``) pass at INFO.

    Keeps library chatter (``google_genai.*``, ``httpx`` request URLs) out of the logs.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno >= logging.WARNING or record.name.startswith(FIRST_PARTY_PREFIXES)


class NoExceptionDetail(logging.Filter):
    """Reduce a record carrying an exception to its class name.

    The message and args may embed exception text or PHI (a FastAPI ResponseValidationError
    embeds the offending ``input``), so the whole message is replaced, not just the traceback.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.exc_info
        if exc or record.exc_text:
            name = exc[0].__name__ if exc and exc[0] else "Exception"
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
        is_event = fields is not None and (self.event_loggers is None or exc_class is None)
        if self.event_loggers is not None and not is_event and exc_class is None:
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
        record.json_fields = {**out, **extra}
        return True


class _StderrHandler(StructuredLogHandler):
    """`StructuredLogHandler` writing to whatever sys.stderr is at emit time (survives swaps)."""

    def __init__(self) -> None:
        super().__init__(stream=sys.stderr)

    @property
    def stream(self):
        return sys.stderr

    @stream.setter
    def stream(self, _value) -> None:
        pass


def make_handler(privacy_filter: PhiFilter) -> logging.Handler:
    h = _StderrHandler()
    # Sanitize records before StructuredLogHandler's CloudLoggingFilter reads their extras.
    h.filters[:0] = [FirstPartyInfoFilter(), NoExceptionDetail(), privacy_filter]
    return h


def has_handler(logger: logging.Logger) -> bool:
    return any(getattr(h, _HANDLER_MARK, False) for h in logger.handlers)


def _marked(handler: logging.Handler) -> bool:
    return any(getattr(handler, m, False) for m in _PER_LOGGER_MARKS)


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
        for h in [h for h in lg.handlers if name in LITELLM_LOGGERS or _marked(h)]:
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
