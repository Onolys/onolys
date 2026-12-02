"""Send structured calls and coordinate calls that share a cached prefix."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence

from pydantic import BaseModel

from onolys_engine.implementation.utils.constants import DEFAULT_TIER

from .types import LLMClient, LLMRequest, LLMResult, Message, MetricsCollector


async def send_json(
    client: LLMClient,
    messages: list[Message],
    schema: type[BaseModel] | dict,
    *,
    model: str = DEFAULT_TIER,
    metrics: MetricsCollector | None = None,
    max_tokens: int | None = None,
    deadline: float | None = None,
    unit: str | None = None,
    retry_bad_output: bool = True,
) -> LLMResult:
    """One call whose reply must match `schema` (a pydantic model class or a JSON schema)."""
    is_model = isinstance(schema, type)
    req = LLMRequest(
        messages=messages,
        model=model,
        response_model=schema if is_model else None,
        response_schema=None if is_model else schema,
        max_tokens=max_tokens,
        deadline=deadline,
        unit=unit,
        retry_bad_output=retry_bad_output,
    )
    return await client.send(req, metrics)


async def send_cached(
    client: LLMClient,
    prefixes: list[str],
    messages: list[Message],
    schema: type[BaseModel] | dict,
    **kwargs,
) -> LLMResult:
    """`send_json` with `prefixes` as leading system messages, each a cache breakpoint. The
    caller runs one such call to completion before fanning out the rest (`warm_then_fanout`),
    so later calls can read the cache the first one wrote."""
    lead = [Message("system", p, cache=True) for p in prefixes]
    return await send_json(client, [*lead, *messages], schema, **kwargs)


async def warm_then_fanout[T, U](
    first: Callable[[], Awaitable[T]],
    rest: Sequence[Callable[[], Awaitable[U]]],
) -> tuple[T, list[U]]:
    """Finish the call that writes the cache before starting calls that share its prefix.

    Pass zero-argument callables so no request starts early. Errors propagate, and results
    from the concurrent calls follow input order.
    """
    warmed = await first()
    pending = [asyncio.ensure_future(call()) for call in rest]
    try:
        results = await asyncio.gather(*pending)
    except Exception:
        # Let siblings finish recording their usage before the caller handles the failure.
        await asyncio.gather(*pending, return_exceptions=True)
        raise
    return warmed, list(results)
