"""Validate and account for a classifier decision across its attempts."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from math import isfinite

from .errors import LLMBadOutput, LLMTimeout, error_kind
from .types import DecisionAnswer, DecisionRequest, DecisionResult, MetricsCollector, Usage


def _validate_answers(
    req: DecisionRequest, answers: Mapping[str, object]
) -> dict[str, DecisionAnswer]:
    """Require each requested answer to use allowed labels and finite probabilities from zero to
    one."""
    validated = {}
    for question in req.questions:
        answer = answers.get(question.name)
        if isinstance(answer, DecisionAnswer):
            choice, probabilities = answer.choice, answer.probabilities
        elif isinstance(answer, Mapping):
            choice, probabilities = answer.get("choice"), answer.get("probabilities")
        else:
            raise LLMBadOutput("Decision output was missing a choice answer")
        labels = {label for label, _ in question.choices}
        if not isinstance(choice, str) or choice not in labels:
            raise LLMBadOutput("Decision output used an unknown choice")
        if not isinstance(probabilities, Mapping) or not probabilities:
            raise LLMBadOutput("Decision output was missing probabilities")
        if not probabilities.keys() <= labels or choice not in probabilities:
            raise LLMBadOutput("Decision output did not match the requested labels")
        if any(
            isinstance(p, bool) or not isinstance(p, (float, int))
            or not isfinite(p) or not 0 <= p <= 1
            for p in probabilities.values()
        ):
            raise LLMBadOutput("Decision output had an invalid probability")
        validated[question.name] = DecisionAnswer(choice, dict(probabilities))
    return validated


def _total_usage(responses: list[Usage]) -> Usage:
    """Sum token counts across responses and report a cost only when every response gives one."""
    costs = [usage.cost_usd for usage in responses]
    return Usage(
        input_tokens=sum(usage.input_tokens for usage in responses),
        output_tokens=sum(usage.output_tokens for usage in responses),
        cache_read_tokens=sum(usage.cache_read_tokens for usage in responses),
        cache_write_tokens=sum(usage.cache_write_tokens for usage in responses),
        cost_usd=(
            sum(cost for cost in costs if cost is not None)
            if costs and None not in costs else None
        ),
    )


async def complete_decision(
    req: DecisionRequest,
    model: str,
    metrics: MetricsCollector | None,
    attempt: Callable[[], Awaitable[tuple[Mapping[str, object], Usage]]],
    *,
    on_bad_output: Callable[[int, LLMBadOutput], None] | None = None,
) -> DecisionResult:
    """Retry malformed output once and record the usage for the whole decision."""
    started = time.monotonic()
    remaining = req.deadline - started if req.deadline is not None else None
    responses: list[Usage] = []
    attempts = 0
    failure = None
    try:
        if remaining is not None and remaining <= 0:
            raise LLMTimeout("Decision deadline expired")
        async with asyncio.timeout(remaining):
            for attempts in (1, 2):
                try:
                    answers, usage = await attempt()
                    responses.append(usage)
                    validated = _validate_answers(req, answers)
                    break
                except LLMBadOutput as error:
                    if on_bad_output is not None:
                        on_bad_output(attempts, error)
                    if attempts == 2:
                        raise
                    if req.deadline is not None and time.monotonic() >= req.deadline:
                        raise LLMTimeout("Decision deadline expired") from None
    except TimeoutError as exc:
        failure = "timeout"
        raise LLMTimeout("Decision deadline expired") from exc
    except asyncio.CancelledError:
        failure = "cancelled"
        raise
    except Exception as exc:
        failure = error_kind(exc)
        raise
    finally:
        usage = _total_usage(responses)
        latency_ms = (time.monotonic() - started) * 1000
        if metrics is not None:
            metrics.record(req, model, usage, latency_ms, attempts, failure is None, failure)
    return DecisionResult(
        answers=validated, usage=usage, latency_ms=latency_ms, model=model, attempts=attempts
    )
