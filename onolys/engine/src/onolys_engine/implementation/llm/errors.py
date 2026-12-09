"""Typed LLM errors, provider failure mapping, and retry classification."""

import logging
import os

from onolys_engine.implementation.utils.constants import TRANSIENT_ERROR_TYPES, TRANSIENT_STATUSES
from onolys_engine.implementation.utils.safe_log import log_event, sanitize_provider_text

from .routes import Route
from .types import DecisionRequest, LLMRequest


class LLMError(Exception):
    """Provider fields are set by the client on provider failures (sanitized, see safe_log)."""

    provider: str | None = None
    model: str | None = None
    http_status: int | None = None
    error_type: str | None = None
    provider_error: str | None = None


class LLMTimeout(LLMError):
    """The per-call timeout elapsed."""


class LLMUnavailable(LLMError):
    """Provider down, or auth failure."""


class LLMRateLimited(LLMError):
    """HTTP 429/529. The client backs off and retries within the deadline; raised only when the
    deadline leaves no room. `retry_after` is the provider's hint in seconds, if any."""

    def __init__(self, message: str = "LLM rate limited", retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class LLMCreditsExhausted(LLMError):
    """The provider account is out of credit or quota (HTTP 402, OpenAI `insufficient_quota`,
    Anthropic low credit balance). Permanent: retrying cannot help until someone tops up."""


class LLMBadOutput(LLMError):
    """Output unparseable or schema-invalid after the retry."""


class FixtureMiss(LLMError):
    """No recorded fixture for this request (never falls back to the network)."""


def is_transient(exc: BaseException) -> bool:
    """True when retrying the same call may succeed.

    Looks at `exc` and its `__cause__`/`__context__` chain for the nearest `LLMError`; any
    other exception is not an LLM failure, so False. Reads only the structured fields set by the
    client (`http_status`, `error_type`), never `provider_error` text. Defaults: 529 is
    transient, 400 permanent. `LLMBadOutput` (after the engine's retry), `FixtureMiss` and
    `LLMCreditsExhausted` are permanent; `LLMTimeout`/`LLMRateLimited` always transient; an
    `LLMUnavailable` with no status or type is transient (unknown provider blip).
    """
    err = _nearest_llm_error(exc)
    if err is None or isinstance(err, (LLMBadOutput, FixtureMiss, LLMCreditsExhausted)):
        return False
    if isinstance(err, (LLMTimeout, LLMRateLimited)):
        return True
    if err.http_status is not None:
        return err.http_status in TRANSIENT_STATUSES
    if err.error_type is not None:
        return err.error_type in TRANSIENT_ERROR_TYPES
    return isinstance(err, LLMUnavailable)


def _nearest_llm_error(exc: BaseException) -> LLMError | None:
    """Walk causes and context to find the first model error, stopping at a cycle."""
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        if isinstance(cur, LLMError):
            return cur
        seen.add(id(cur))
        cur = cur.__cause__ or cur.__context__
    return None


def error_kind(exc: BaseException | None) -> str:
    """Label model failures for metrics. Use 'error' for unknown or missing exceptions."""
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
    """Read the HTTP status off the exception or its response when available."""
    code = getattr(exc, "status_code", None)
    if code is None:
        code = getattr(getattr(exc, "response", None), "status_code", None)
    return code if isinstance(code, int) else None


def _request_secrets(req: LLMRequest, route: Route) -> list[str]:
    """Texts that must never reach a log: the request messages and secret-looking env values."""
    secrets = [m.content for m in req.messages]
    secrets.extend(
        value for name, value in os.environ.items()
        if value and (name == route.api_key_env or any(
            part in name.upper() for part in ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
        ))
    )
    return secrets


def record_provider_error(
    exc: BaseException, req: LLMRequest | DecisionRequest, route: Route, raised: LLMError
) -> LLMError:
    """Log one `llm_provider_error` WARNING and expose the same fields on the raised error.

    Chat error text goes through the one sanitizer, with the request text and env secrets named.
    Decisions expose only structured diagnostics because provider text can echo request fragments.
    """
    provider, _, model = route.litellm_id.partition("/")
    fields = {
        "provider": provider or None,
        "model": model or None,
        "http_status": provider_status(exc),
        "error_type": type(exc).__name__,
    }
    if isinstance(req, LLMRequest):
        fields["provider_error"] = sanitize_provider_text(
            str(exc), secrets=_request_secrets(req, route)
        )
    for name, value in fields.items():
        setattr(raised, name, value)
    # None (e.g. http_status on a timeout) is omitted: clean_value would render it as "None".
    log_event(
        "llm_provider_error", logging.WARNING,
        **{k: v for k, v in fields.items() if v is not None},
    )
    return raised


def _is_rate_limit(exc: BaseException) -> bool:
    """Treat HTTP 429, HTTP 529 and RateLimitError as provider throttling."""
    return provider_status(exc) in (429, 529) or type(exc).__name__ == "RateLimitError"


def provider_retry_after(exc: BaseException) -> float | None:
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


def _error_payloads(exc: BaseException) -> list[dict]:
    """Provider JSON error objects: LiteLLM's `body`, else the HTTP response body."""
    payloads: list = [getattr(exc, "body", None)]
    try:
        payloads.append(exc.response.json())  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass
    out = []
    for p in payloads:
        if isinstance(p, dict):
            out.append(p)
            if isinstance(p.get("error"), dict):
                out.append(p["error"])
    return out


def _is_credits_exhausted(exc: BaseException) -> bool:
    """HTTP 402, OpenAI `insufficient_quota`, or an Anthropic 400 naming the credit balance.

    Anthropic has no machine code, so it is matched on the message and only for a 400."""
    status = provider_status(exc)
    if status == 402:
        return True
    payloads = _error_payloads(exc)
    if getattr(exc, "code", None) == "insufficient_quota" or any(
        "insufficient_quota" in (p.get("code"), p.get("type")) for p in payloads
    ):
        return True
    if status == 400:
        texts = [str(exc)] + [str(p.get("message", "")) for p in payloads]
        return any("credit balance is too low" in t.lower() for t in texts)
    return False


def map_provider_error(exc: Exception, req: LLMRequest | DecisionRequest, route: Route) -> LLMError:
    """Translate provider failures into safe engine errors and keep any retry delay."""
    name = type(exc).__name__
    if name in ("Timeout", "APITimeoutError"):
        return record_provider_error(exc, req, route, LLMTimeout("LLM call timed out"))
    if _is_credits_exhausted(exc):
        return record_provider_error(
            exc, req, route, LLMCreditsExhausted("LLM provider credits exhausted")
        )
    if _is_rate_limit(exc):
        return record_provider_error(
            exc, req, route,
            LLMRateLimited(
                f"LLM provider rate limited ({provider_status(exc) or name})",
                retry_after=provider_retry_after(exc),
            ),
        )
    err = LLMUnavailable(f"LLM provider error: {name}")
    return record_provider_error(exc, req, route, err)
