"""LiteLLM-backed client: route-driven kwargs, per-route semaphore, error mapping.

Transport retries (429/5xx/timeouts) are LiteLLM's own (`num_retries`, exponential backoff of its
own); `Retry-After` is read only to fill `LLMRateLimited.retry_after` on the final error, it is not
waited on here. This client adds the output-schema retry (up to `1 + route.max_retries` attempts,
with the route's backoff) and the run deadline."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import time
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from onolys_engine.constants import (
    MIN_ATTEMPT_S,
    PROVIDER_ECHO_MARKERS,
    PROVIDER_ERROR_MAX_CHARS,
    RETRY_MARGIN_S,
)
from onolys_engine.errors import ConfigError
from onolys_engine.safe_log import log_event, sanitize_provider_text

from .config import LLMConfig
from .errors import LLMBadOutput, LLMError, LLMRateLimited, LLMTimeout, LLMUnavailable
from .quiet import quiet_litellm
from .routes import Route, resolve_preset
from .schema import to_provider_schema
from .types import LLMRequest, LLMResult, Message, MetricsCollector, Usage

_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


def _unfence(text: str) -> str:
    """Some models wrap JSON replies in a markdown fence even when asked for a bare object."""
    m = _FENCE.match(text)
    return m.group(1) if m else text


def _get(obj: Any, name: str, default: Any = 0) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _usage(resp: Any) -> Usage:
    u = _get(resp, "usage", None)
    details = _get(u, "prompt_tokens_details", None)
    cache_read = _get(u, "cache_read_input_tokens", 0) or _get(details, "cached_tokens", 0)
    # Unknown/custom models are usable even when LiteLLM has no price for them.
    from litellm import completion_cost

    quiet_litellm()
    try:
        cost = completion_cost(completion_response=resp)
    except Exception:
        cost = None
    return Usage(
        input_tokens=int(_get(u, "prompt_tokens", 0) or 0),
        output_tokens=int(_get(u, "completion_tokens", 0) or 0),
        cache_read_tokens=int(cache_read or 0),
        cache_write_tokens=int(_get(u, "cache_creation_input_tokens", 0) or 0),
        cost_usd=cost,
    )


def _kind(exc: BaseException | None) -> str:
    if isinstance(exc, LLMTimeout):
        return "timeout"
    if isinstance(exc, LLMBadOutput):
        return "bad_output"
    if isinstance(exc, LLMRateLimited):
        return "rate_limited"
    if isinstance(exc, LLMUnavailable):
        return "unavailable"
    return "error"


def _status(exc: BaseException) -> int | None:
    code = getattr(exc, "status_code", None)
    if code is None:
        code = getattr(getattr(exc, "response", None), "status_code", None)
    return code if isinstance(code, int) else None


def _safe_provider_message(exc: BaseException, req: LLMRequest, route: Route) -> str:
    """Keep short provider diagnostics while removing credentials and request text."""
    message = str(exc)
    for marker in PROVIDER_ECHO_MARKERS:  # drop echoed request content before anything else
        cut = message.find(marker)
        if cut != -1:
            message = message[:cut] + "[REQUEST ECHO REMOVED]"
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


def _record_provider_error(
    exc: BaseException, req: LLMRequest, route: Route, raised: LLMError
) -> LLMError:
    """Log one `llm_provider_error` WARNING and expose the same fields on the raised error.

    `provider_error` gets the request-aware redaction first, then the generic sanitizer.
    """
    provider, _, model = route.litellm_id.partition("/")
    fields = {
        "provider": provider or None,
        "model": model or None,
        "http_status": _status(exc),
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
    return _status(exc) in (429, 529) or type(exc).__name__ == "RateLimitError"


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


def _provider_messages(route: Route, messages: list[Message]) -> list[dict[str, Any]]:
    """Messages in the provider's shape. Consecutive system messages form one system prompt:
    with Anthropic caching, one text block each (cache-marked ones get `cache_control`);
    otherwise their texts joined by a blank line."""
    anthropic = route.caching_mode == "anthropic_ephemeral"
    out: list[dict[str, Any]] = []
    i = 0
    while i < len(messages):
        group = [messages[i]]
        if messages[i].role == "system":
            while i + 1 < len(messages) and messages[i + 1].role == "system":
                i += 1
                group.append(messages[i])
        i += 1
        role = group[0].role
        if anthropic and any(m.cache for m in group):
            blocks = [
                {"type": "text", "text": m.content,
                 **({"cache_control": {"type": "ephemeral"}} if m.cache else {})}
                for m in group
            ]
            out.append({"role": role, "content": blocks})
        else:
            out.append({"role": role, "content": "\n\n".join(m.content for m in group)})
    return out


class LiteLLMClient:
    """Every limit and provider quirk is read from the request's route (see routes.py)."""

    def __init__(self, settings: LLMConfig) -> None:
        self._s = settings
        self.routes: dict[str, Route] = (
            dict(settings.routes)
            if settings.routes is not None
            else resolve_preset(settings.preset)[0]
        )
        self._sems: dict[str, asyncio.Semaphore] = {}

    def _route(self, name: str) -> Route:
        try:
            return self.routes[name]
        except KeyError:
            raise ConfigError(f"unknown LLM route {name!r}") from None

    def _sem(self, name: str) -> asyncio.Semaphore:
        """One semaphore per route, sized by the route's max_concurrency."""
        sem = self._sems.get(name)
        if sem is None:
            sem = self._sems[name] = asyncio.Semaphore(self._route(name).max_concurrency)
        return sem

    @staticmethod
    def _response_format(route: Route, req: LLMRequest) -> dict[str, Any]:
        if route.structured_output_mode == "json_object":
            return {"type": "json_object"}
        return {
            "type": "json_schema",
            "json_schema": {
                "name": req.response_model.__name__ if req.response_model else "response",
                "schema": (
                    req.response_model.model_json_schema() if req.response_model
                    else to_provider_schema(req.response_schema)
                ),
                "strict": True,
            },
        }

    @staticmethod
    def _limits(route: Route, req: LLMRequest) -> tuple[int, float]:
        """(max_tokens, timeout_s): the request's value, or the route's; never above the route's."""
        max_tokens = min(req.max_tokens or route.max_output_tokens, route.max_output_tokens)
        timeout_s = min(req.timeout_s or route.timeout_s, route.timeout_s)
        return max_tokens, timeout_s

    @staticmethod
    def _attempt_timeout(req: LLMRequest, timeout_s: float) -> float:
        """The route timeout, clamped to what is left of the run deadline (no deadline: as is)."""
        if req.deadline is None:
            return timeout_s
        return max(1.0, min(timeout_s, req.deadline - time.monotonic() - RETRY_MARGIN_S))

    @staticmethod
    def _can_retry(req: LLMRequest, timeout_s: float) -> bool:
        """Whether a retry is worth starting: always without a deadline, else if enough is left."""
        if req.deadline is None:
            return True
        window = min(timeout_s, MIN_ATTEMPT_S)
        return req.deadline - time.monotonic() >= window + RETRY_MARGIN_S

    def _kwargs(self, req: LLMRequest, route: Route, timeout_s: float) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": route.litellm_id,
            "messages": _provider_messages(route, req.messages),
            "response_format": self._response_format(route, req),
            "max_tokens": self._limits(route, req)[0],
            "timeout": timeout_s,
            "drop_params": True,
            "num_retries": route.max_retries if self._can_retry(req, timeout_s) else 0,
        }
        if route.supports_temperature:
            kwargs["temperature"] = req.temperature
        kwargs.update(route.extra_params)  # provider quirks live in the route, not in code
        return kwargs

    async def send(self, req: LLMRequest, metrics: MetricsCollector | None = None) -> LLMResult:
        route = self._route(req.model)
        timeout_s = self._limits(route, req)[1]
        model = route.litellm_id
        started = time.monotonic()
        attempts = 0
        usage = Usage()
        received_response = False

        def account(response_usage: Usage) -> None:
            nonlocal usage, received_response
            cost = response_usage.cost_usd
            if received_response:
                cost = (
                    usage.cost_usd + cost
                    if usage.cost_usd is not None and cost is not None
                    else None
                )
            usage = Usage(
                input_tokens=usage.input_tokens + response_usage.input_tokens,
                output_tokens=usage.output_tokens + response_usage.output_tokens,
                cache_read_tokens=usage.cache_read_tokens + response_usage.cache_read_tokens,
                cache_write_tokens=usage.cache_write_tokens + response_usage.cache_write_tokens,
                cost_usd=cost,
            )
            received_response = True

        try:
            while True:  # the output-schema retry: a reply that does not fit is asked for again
                attempts += 1
                try:
                    parsed = await self._once(req, route, timeout_s, account)
                    break
                except LLMBadOutput as exc:
                    if (
                        not req.retry_bad_output
                        or attempts > route.max_retries
                        or getattr(exc, "no_retry", False)
                        or not self._can_retry(req, timeout_s)
                    ):
                        raise
                    await asyncio.sleep(route.backoff_s * 2 ** (attempts - 1))
            result = LLMResult(
                parsed=parsed,
                usage=usage,
                latency_ms=(time.monotonic() - started) * 1000,
                model=model,
                attempts=attempts,
            )
            self._record(metrics, req, model, result.usage, result.latency_ms, attempts, True)
            return result
        except asyncio.CancelledError:
            self._record(
                metrics, req, model, usage, (time.monotonic() - started) * 1000,
                attempts, False, "cancelled",
            )
            raise
        except Exception:
            self._record(
                metrics, req, model, usage, (time.monotonic() - started) * 1000, attempts, False,
                _kind(sys.exc_info()[1]),
            )  # fmt: skip
            raise

    @staticmethod
    def _record(metrics, req, model, usage, latency_ms, attempts, ok, error_kind=None) -> None:
        if metrics is not None:
            metrics.record(req, model, usage, latency_ms, attempts, ok, error_kind)

    async def _once(
        self, req: LLMRequest, route: Route, timeout_s: float, account: Callable[[Usage], None]
    ):
        import litellm

        quiet_litellm()
        async with self._sem(req.model):
            timeout_s = self._attempt_timeout(req, timeout_s)  # after any semaphore wait
            try:
                async with asyncio.timeout(self._outer_timeout(req, timeout_s, route)):
                    resp = await litellm.acompletion(**self._kwargs(req, route, timeout_s))
            except TimeoutError as exc:
                raise _record_provider_error(
                    exc, req, route, LLMTimeout("LLM call timed out")
                ) from exc
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                raise self._map_error(exc, req, route) from exc
        # Received responses are billable even when parsing or validation fails below.
        account(_usage(resp))
        try:
            if _get(resp.choices[0], "finish_reason", None) == "length":
                trunc = LLMBadOutput("LLM output cut off at the token limit")
                trunc.no_retry = True  # type: ignore[attr-defined]
                raise trunc
            content = resp.choices[0].message.content
            parsed = json.loads(_unfence(content))
            if req.response_model is not None:
                parsed = req.response_model.model_validate(parsed)
            elif not isinstance(parsed, dict):
                raise ValueError("dynamic schema response must be a JSON object")
        except LLMBadOutput:
            raise
        except (ValueError, TypeError, AttributeError, IndexError, ValidationError) as exc:
            raise LLMBadOutput("LLM output was not valid for the schema") from exc
        return parsed

    @staticmethod
    def _outer_timeout(req: LLMRequest, timeout_s: float, route: Route) -> float | None:
        """Bound the whole call, LiteLLM's own retries included: the run deadline if there is
        one, else every attempt's timeout plus the retries."""
        if req.deadline is not None:
            return max(1.0, req.deadline - time.monotonic())
        return timeout_s * (1 + route.max_retries) + route.backoff_s * 2**route.max_retries

    @staticmethod
    def _map_error(exc: Exception, req: LLMRequest, route: Route) -> LLMError:
        name = type(exc).__name__
        if name in ("Timeout", "APITimeoutError"):
            return _record_provider_error(exc, req, route, LLMTimeout("LLM call timed out"))
        if _is_rate_limit(exc):
            return _record_provider_error(
                exc, req, route,
                LLMRateLimited(
                    f"LLM provider rate limited ({_status(exc) or name})",
                    retry_after=_retry_after(exc),
                ),
            )
        err = LLMUnavailable(f"LLM provider error: {name}")
        return _record_provider_error(exc, req, route, err)
