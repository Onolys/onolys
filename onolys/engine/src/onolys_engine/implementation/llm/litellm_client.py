"""LiteLLM-backed client: route-driven kwargs, per-route semaphore, error mapping.

Chat uses LiteLLM's transport retries and can retry invalid output up to `route.max_retries` times.
Decisions manage transport retries here and retry malformed answers once. Both honor the run
deadline.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from math import isfinite
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from onolys_engine.implementation.utils.constants import (
    LITELLM_LOG_ENV,
    LITELLM_LOGGERS,
    MIN_ATTEMPT_S,
    RETRY_MARGIN_S,
)
from onolys_engine.implementation.utils.errors import ConfigError
from onolys_engine.implementation.utils.safe_log import model_failure_logging_enabled

from . import prices
from .decisions import complete_decision
from .errors import (
    LLMBadOutput,
    LLMTimeout,
    error_kind,
    is_transient,
    map_provider_error,
    provider_retry_after,
    record_provider_error,
)
from .failure_log import ReplyDiagnostic
from .routes import Route, resolve_preset
from .schema import to_provider_schema
from .types import (
    DecisionRequest,
    DecisionResult,
    LLMConfig,
    LLMRequest,
    LLMResult,
    Message,
    MetricsCollector,
    Usage,
)

if TYPE_CHECKING:
    from litellm import Router

_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


def quiet_litellm() -> None:
    """Strip LiteLLM's own stderr handlers and pin its loggers to WARNING. Idempotent.

    Call right after a lazy ``import litellm`` (it adds handlers and may reset levels at
    import). Does nothing while litellm is not imported, so api/voice never pay for it.
    """
    os.environ.pop(LITELLM_LOG_ENV, None)
    litellm = sys.modules.get("litellm")
    if litellm is None:
        return
    litellm.suppress_debug_info = True
    for name in LITELLM_LOGGERS:
        lg = logging.getLogger(name)
        for h in list(lg.handlers):
            lg.removeHandler(h)
        lg.propagate = True
        lg.setLevel(logging.WARNING)


def _unfence(text: str) -> str:
    """Some models wrap JSON replies in a markdown fence even when asked for a bare object."""
    m = _FENCE.match(text)
    return m.group(1) if m else text


def _get(obj: Any, name: str, default: Any = 0) -> Any:
    """Read a field from either a dictionary or an SDK object, with a fallback for missing data."""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _cost(resp: Any, model: str, usage: Usage) -> float | None:
    """LiteLLM's reported cost; else the shared price resolver; None when unpriced."""
    from litellm import completion_cost
    from litellm.exceptions import ModelNotMappedError

    quiet_litellm()
    try:
        reported = completion_cost(completion_response=resp)
    except ModelNotMappedError:
        reported = None
    return prices.resolve_cost(replace(usage, cost_usd=reported), model)


def _usage(resp: Any, model: str) -> Usage:
    """Collect provider token counts and cost, accepting both cache-read field shapes."""
    u = _get(resp, "usage", None)
    details = _get(u, "prompt_tokens_details", None)
    cache_read = _get(u, "cache_read_input_tokens", 0) or _get(details, "cached_tokens", 0)
    tokens = Usage(
        input_tokens=int(_get(u, "prompt_tokens", 0) or 0),
        output_tokens=int(_get(u, "completion_tokens", 0) or 0),
        cache_read_tokens=int(cache_read or 0),
        cache_write_tokens=int(_get(u, "cache_creation_input_tokens", 0) or 0),
    )
    return replace(tokens, cost_usd=_cost(resp, model, tokens))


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

    def __init__(self, settings: LLMConfig, *, router: Router | None = None) -> None:
        # Validate the configured rates before the client can make a billable request.
        prices.price_book()
        self._s = settings
        self._router = router
        self.routes: dict[str, Route] = (
            dict(settings.routes)
            if settings.routes is not None
            else resolve_preset(settings.preset)[0]
        )
        self._sems: dict[str, asyncio.Semaphore] = {}

    def _route(self, name: str) -> Route:
        """Look up the configured model alias and report a configuration error when it is absent."""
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
        """Ask the provider for either a JSON object or a strict schema, as the route allows."""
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
    def _attempt_timeout(req: LLMRequest | DecisionRequest, timeout_s: float) -> float:
        """The route timeout, clamped to what is left of the run deadline (no deadline: as is)."""
        if req.deadline is None:
            return timeout_s
        return max(1.0, min(timeout_s, req.deadline - time.monotonic() - RETRY_MARGIN_S))

    @staticmethod
    def _can_retry(
        req: LLMRequest | DecisionRequest, timeout_s: float, *, delay: float = 0
    ) -> bool:
        """Whether a retry is worth starting: always without a deadline, else if enough is left."""
        if req.deadline is None:
            return True
        window = min(timeout_s, MIN_ATTEMPT_S)
        return req.deadline - time.monotonic() >= delay + window + RETRY_MARGIN_S

    def _kwargs(self, req: LLMRequest, route: Route, timeout_s: float) -> dict[str, Any]:
        """Set provider arguments from route limits, supported options and route overrides."""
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

    async def decide(
        self, req: DecisionRequest, metrics: MetricsCollector | None = None
    ) -> DecisionResult:
        """Resolve the route and validate the provider's answers against the requested choices."""
        route = self._route(req.model)
        output = None
        sdk_error = None

        capture_enabled = model_failure_logging_enabled()

        def capture(answers, refusal):
            nonlocal output
            output = json.dumps({"answers": answers, "refusal": refusal}, default=str)

        def capture_error(error):
            nonlocal sdk_error
            sdk_error = error

        async def attempt():
            nonlocal output, sdk_error
            output = sdk_error = None
            return await self._decision_once(
                req, route, capture if capture_enabled else None,
                capture_error if capture_enabled else None,
            )

        def rejected(attempt_number, error):
            diagnostic = ReplyDiagnostic(
                route.litellm_id, req.unit, attempt_number, output, key_env=route.api_key_env,
            )
            diagnostic.reject(str(error), sdk_error or error)

        return await complete_decision(
            req, route.litellm_id, metrics, attempt,
            on_bad_output=rejected if capture_enabled else None,
        )

    async def _decision_once(
        self, req: DecisionRequest, route: Route, capture: Callable | None = None,
        capture_error: Callable[[BaseException], None] | None = None,
    ) -> tuple[dict[str, object], Usage]:
        """Extract native choice answers and billable usage for validation and metrics."""
        resp = await self._decision_response(req, route, capture_error)
        reply_answers = _get(resp, "answers", None) or {}
        if capture is not None:
            capture(
                {name: answer.model_dump(mode="json") if hasattr(answer, "model_dump") else answer
                 for name, answer in reply_answers.items()},
                _get(resp, "refusal", None),
            )
        answers = {
            name: {
                "choice": _get(answer, "choice", None),
                "probabilities": _get(answer, "probabilities", None),
            }
            for name, answer in reply_answers.items()
            if _get(answer, "type", None) == "choice"
        }
        tokens = _get(resp, "usage", None)
        if tokens is None:
            return answers, Usage()
        usage = Usage(
            input_tokens=_get(tokens, "input_tokens"),
            output_tokens=_get(tokens, "output_tokens"),
            cache_read_tokens=_get(tokens, "cached_tokens"),
            cache_write_tokens=_get(tokens, "cache_write_tokens"),
        )
        return answers, replace(usage, cost_usd=_cost(resp, route.litellm_id, usage))

    async def _decision_response(
        self, req: DecisionRequest, route: Route,
        capture_error: Callable[[BaseException], None] | None = None,
    ) -> Any:
        """Call the native classifier within route limits and retry transient failures if time
        permits."""
        import litellm
        from litellm.llms.base_llm.decisions.transformation import (
            DecisionsResponseValidationError,
        )

        # The native response preserves every probability label for the engine validator.
        questions = {
            question.name: {
                "type": "choice",
                "instructions": question.instructions,
                "criteria": dict(question.choices),
            }
            for question in req.questions
        }
        quiet_litellm()
        api_key = os.environ.get(route.api_key_env) if route.api_key_env else None
        retries = 0
        while True:
            retry_after = None
            try:
                async with self._sem(req.model):
                    timeout_s = self._attempt_timeout(req, route.timeout_s)
                    async with asyncio.timeout(timeout_s):
                        return await litellm.adecisions(
                            model=route.litellm_id,
                            api_key=api_key,
                            state=req.input,
                            questions=questions,
                            timeout=timeout_s,
                            # LiteLLM's decisions path leaves transport retries to the caller.
                            num_retries=0,
                        )
            except TimeoutError as exc:
                failure = record_provider_error(exc, req, route, LLMTimeout("LLM call timed out"))
            except Exception as exc:
                # LiteLLM wraps response validation errors as provider 500s.
                validation_error = next(
                    (e for e in (exc, exc.__cause__)
                     if isinstance(e, DecisionsResponseValidationError)),
                    None,
                )
                if validation_error is not None:
                    failure = LLMBadOutput("LLM provider returned an invalid decision response")
                    if capture_error is not None:
                        capture_error(validation_error.__cause__ or validation_error)
                else:
                    failure = map_provider_error(exc, req, route)
                    retry_after = provider_retry_after(exc)

            # Raise outside the exception handler so provider text is absent from the chain.
            if retries >= route.max_retries or not is_transient(failure):
                raise failure
            delay = route.backoff_s * 2**retries
            if retry_after is not None and isfinite(retry_after):
                delay = max(delay, retry_after)
            if not self._can_retry(req, route.timeout_s, delay=delay):
                raise failure
            await asyncio.sleep(delay)
            retries += 1

    async def send(self, req: LLMRequest, metrics: MetricsCollector | None = None) -> LLMResult:
        """Request a structured reply, retry eligible invalid output and account for every
        attempt."""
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
            while True:  # output-schema retry: a reply that does not fit is asked again at once
                attempts += 1
                try:
                    parsed, diagnostic = await self._once(req, route, timeout_s, account, attempts)
                    break
                except LLMBadOutput as exc:
                    if (
                        not req.retry_bad_output
                        or attempts > route.max_retries
                        or getattr(exc, "no_retry", False)
                        or not self._can_retry(req, timeout_s)
                    ):
                        raise
            result = LLMResult(
                parsed=parsed,
                usage=usage,
                latency_ms=(time.monotonic() - started) * 1000,
                model=model,
                attempts=attempts,
                _diagnostic=diagnostic,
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
                error_kind(sys.exc_info()[1]),
            )  # fmt: skip
            raise

    @staticmethod
    def _record(metrics, req, model, usage, latency_ms, attempts, ok, error_kind=None) -> None:
        """Forward request measurements when the caller supplied a collector."""
        if metrics is not None:
            metrics.record(req, model, usage, latency_ms, attempts, ok, error_kind)

    async def _once(
        self, req: LLMRequest, route: Route, timeout_s: float, account: Callable[[Usage], None],
        attempt: int,
    ):
        """Account for a received reply before parsing it and reject truncation without a retry."""
        import litellm

        quiet_litellm()
        async with self._sem(req.model):
            timeout_s = self._attempt_timeout(req, timeout_s)  # after any semaphore wait
            try:
                async with asyncio.timeout(self._outer_timeout(req, timeout_s, route)):
                    kwargs = self._kwargs(req, route, timeout_s)
                    completion = litellm.acompletion
                    if self._router is not None:
                        completion = self._router.acompletion
                        kwargs["model"] = req.model
                    resp = await completion(**kwargs)
            except TimeoutError as exc:
                raise record_provider_error(
                    exc, req, route, LLMTimeout("LLM call timed out")
                ) from exc
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                raise map_provider_error(exc, req, route) from exc
        # Received responses are billable even when parsing or validation fails below.
        account(_usage(resp, route.litellm_id))
        diagnostic = None
        reason = "missing_response"
        try:
            choice = resp.choices[0]
            finish_reason = _get(choice, "finish_reason", None)
            message = _get(choice, "message", None)
            content = _get(message, "content", None)
            refusal = _get(message, "refusal", None)
            if model_failure_logging_enabled():
                output = refusal if refusal and not content else content
                diagnostic = ReplyDiagnostic(
                    route.litellm_id, req.unit, attempt,
                    output if isinstance(output, str) else None,
                    finish_reason, route.api_key_env,
                )
            if finish_reason == "length":
                reason = "token_limit"
                trunc = LLMBadOutput("LLM output cut off at the token limit")
                trunc.no_retry = True  # type: ignore[attr-defined]
                raise trunc
            reason = "model_refusal" if refusal and not content else (
                "missing_response" if content is None else "invalid_json"
            )
            parsed = json.loads(_unfence(content))
            reason = "schema_validation"
            if req.response_model is not None:
                parsed = req.response_model.model_validate(parsed)
            elif not isinstance(parsed, dict):
                raise ValueError("dynamic schema response must be a JSON object")
        except LLMBadOutput as exc:
            if diagnostic is not None:
                diagnostic.reject(reason, exc)
            raise
        except (ValueError, TypeError, AttributeError, IndexError, ValidationError) as exc:
            if model_failure_logging_enabled():
                if diagnostic is None:
                    diagnostic = ReplyDiagnostic(route.litellm_id, req.unit, attempt, None)
                diagnostic.reject(reason, exc)
            raise LLMBadOutput("LLM output was not valid for the schema") from exc
        return parsed, diagnostic

    @staticmethod
    def _outer_timeout(
        req: LLMRequest, timeout_s: float, route: Route
    ) -> float | None:
        """Bound the whole call, LiteLLM's own retries included: the run deadline if there is
        one, else every attempt's timeout plus the retries."""
        if req.deadline is not None:
            return max(1.0, req.deadline - time.monotonic())
        return timeout_s * (1 + route.max_retries) + route.backoff_s * 2**route.max_retries
