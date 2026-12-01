"""Structured, PHI-free API logs.

Cloud Logging's `StructuredLogHandler` (google-cloud-logging) writes one JSON object per line on
stderr: Cloud Logging reads `severity` and `message` and exposes the rest as `jsonPayload.*` (the
prod alert filters on `jsonPayload.status="failed"`, the runbook on `jsonPayload.request_id`).

`PhiFilter` (a `logging.Filter` on that handler) is the PHI gate: a record's `fields` keep only
`ALLOWED_FIELDS` names (the engine's `LOG_FIELDS` plus `API_FIELDS`; text-like names always drop),
string values are capped, and the bound log ids ride along. Values are ids, codes and numbers only.
"""

import contextlib
import hashlib
import hmac
import logging
import re
import threading
from collections.abc import Iterator, Mapping
from contextvars import ContextVar, Token
from types import MappingProxyType
from typing import Any

from onolys_engine import LOG_FIELDS
from starlette.requests import HTTPConnection

from onolys_api.config import Settings
from onolys_api.log_privacy import (
    PhiFilter,
    guard_uvicorn_exceptions,
    install_handler,
)
from onolys_api.log_privacy import make_handler as make_structured_handler

API_FIELDS = frozenset({
    "uid_hash", "session_id", "run_id", "step", "status", "attempt", "duration_ms",
    "auth_kind", "error_code", "exc_class", "request_id", "code_version",
    "method", "route", "stt_operation", "poll_n", "elapsed_s", "outcome",
    "email_kind", "provider_status", "from_state", "counted", "reason",
    # STT, voice and rating
    "audio_ms", "stt_provider", "stt_model", "job_id",
    "voice_provider", "voice_model", "voice", "frames",
    "final", "issues", "no_rating",
    # interview audio check and version fields
    "interview_id", "uploaded_s", "relay_s", "diff_s", "threshold_s", "result",
    "revision", "relay_version", "relay_revision", "web_version", "user_agent", "recorder_mime",
    "audio_engine", "audio_format", "audio_codec", "audio_streams",
})  # fmt: skip
ALLOWED_FIELDS = LOG_FIELDS | API_FIELDS

log = logging.getLogger("onolys_api.events")
_state = {"key": b"", "code_version": "dev"}
_lock = threading.Lock()


# ---- bound log ids (session, run, step, request, client version) ----

CONTEXT_KEYS = ("session_id", "run_id", "step", "request_id", "client_version")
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


def emit(event: str, level: int = logging.INFO, **fields) -> None:
    """Log one line. None values are omitted; `code_version` is always added."""
    kept = {k: v for k, v in fields.items() if v is not None}
    kept.setdefault("code_version", _state["code_version"])
    log.log(level, "%s", event, extra={"fields": kept})


def exception_class(error: BaseException) -> str:
    """Report the class of a wrapped failure without its text."""
    cause = error.__cause__
    if cause is None and error.__suppress_context__:
        cause = error.__context__
    return type(cause or error).__name__


def failed(
    event: str, *, session_id, step, error_code, exc_class, request_id=None, run_id=None
) -> None:
    """The one `status=failed` line of a failed step or run (the alert and runbook match it)."""
    emit(
        event, logging.ERROR, status="failed", session_id=session_id, run_id=run_id, step=step,
        error_code=error_code, exc_class=exc_class, request_id=request_id,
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
