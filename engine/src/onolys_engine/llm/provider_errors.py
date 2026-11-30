"""Provider failures: mapping a provider or timeout exception to a typed `LLMError`, with the
redacted diagnostics logged and set on it (see `safe_log`)."""

import json
import logging
import os
import re

from onolys_engine.constants import PROVIDER_ECHO_MARKERS, PROVIDER_ERROR_MAX_CHARS
from onolys_engine.safe_log import log_event, sanitize_provider_text

from .errors import LLMBadOutput, LLMError, LLMRateLimited, LLMTimeout, LLMUnavailable
from .routes import Route
from .types import DecisionRequest, LLMRequest


def error_kind(exc: BaseException | None) -> str:
    if isinstance(exc, LLMTimeout):
        return "timeout"
    if isinstance(exc, LLMBadOutput):
        return "bad_output"
    if isinstance(exc, LLMRateLimited):
        return "rate_limited"
    if isinstance(exc, LLMUnavailable):
        return "unavailable"
    return "error"


def provider_status(exc: BaseException) -> int | None:
    code = getattr(exc, "status_code", None)
    if code is None:
        code = getattr(getattr(exc, "response", None), "status_code", None)
    return code if isinstance(code, int) else None


def _safe_provider_message(
    exc: BaseException, req: LLMRequest | DecisionRequest, route: Route
) -> str:
    """Keep short provider diagnostics while removing credentials and request text."""
    message = str(exc)
    for marker in PROVIDER_ECHO_MARKERS:  # drop echoed request content before anything else
        cut = message.find(marker)
        if cut != -1:
            message = message[:cut] + "[REQUEST ECHO REMOVED]"
    if isinstance(req, DecisionRequest):
        sensitive = [req.input]
        for question in req.questions:
            sensitive.append(question.instructions)
            sensitive.extend(description for _, description in question.choices)
    else:
        sensitive = [m.content for m in req.messages]
    sensitive.extend(
        value for name, value in os.environ.items()
        if value and (name == route.api_key_env or any(
            part in name.upper() for part in ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
        ))
    )
    forms = {f for s in sensitive if s for f in (s, repr(s)[1:-1], json.dumps(s)[1:-1])}
    for value in sorted(forms, key=len, reverse=True):
        message = message.replace(value, "[REDACTED]")
    message = re.sub(r"(?i)\bBearer\s+[^\s,'\"}]+", "Bearer [REDACTED]", message)
    message = re.sub(
        r"(?i)([\"']?(?:api[_-]?key|x-api-key|x-goog-api-key|access_token|key)"
        r"[\"']?\s*[:=]\s*)[\"']?[^\s,}\"'&]+",
        r"\1[REDACTED]", message,
    )
    return message[:PROVIDER_ERROR_MAX_CHARS]


def record_provider_error(
    exc: BaseException, req: LLMRequest | DecisionRequest, route: Route, raised: LLMError
) -> LLMError:
    """Log one `llm_provider_error` WARNING and expose the same fields on the raised error.

    `provider_error` gets the request-aware redaction first, then the generic sanitizer.
    """
    provider, _, model = route.litellm_id.partition("/")
    fields = {
        "provider": provider or None,
        "model": model or None,
        "http_status": provider_status(exc),
        "error_type": type(exc).__name__,
        "provider_error": sanitize_provider_text(_safe_provider_message(exc, req, route)),
    }
    for name, value in fields.items():
        setattr(raised, name, value)
    # None (e.g. http_status on a timeout) is omitted: clean_value would render it as "None".
    log_event(
        "llm_provider_error", logging.WARNING,
        **{k: v for k, v in fields.items() if v is not None},
    )
    return raised


def _is_rate_limit(exc: BaseException) -> bool:
    return provider_status(exc) in (429, 529) or type(exc).__name__ == "RateLimitError"


def _retry_after(exc: BaseException) -> float | None:
    """Seconds from a `retry-after` header (numeric form only), wherever the exception keeps it."""
    holders = (
        getattr(getattr(exc, "response", None), "headers", None),
        getattr(exc, "litellm_response_headers", None),
        getattr(exc, "headers", None),
    )
    for h in holders:
        if not h:
            continue
        try:
            raw = h.get("retry-after") or h.get("Retry-After")
            if raw is not None:
                value = float(raw)
                if value >= 0:
                    return value
        except (AttributeError, TypeError, ValueError):
            continue
    return None


def map_provider_error(exc: Exception, req: LLMRequest | DecisionRequest, route: Route) -> LLMError:
    name = type(exc).__name__
    if name in ("Timeout", "APITimeoutError"):
        return record_provider_error(exc, req, route, LLMTimeout("LLM call timed out"))
    if _is_rate_limit(exc):
        return record_provider_error(
            exc, req, route,
            LLMRateLimited(
                f"LLM provider rate limited ({provider_status(exc) or name})",
                retry_after=_retry_after(exc),
            ),
        )
    err = LLMUnavailable(f"LLM provider error: {name}")
    return record_provider_error(exc, req, route, err)
