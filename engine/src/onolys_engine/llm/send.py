"""Send helpers on top of a client's single `send`: JSON replies and cached prefixes."""

from pydantic import BaseModel

from onolys_engine.constants import DEFAULT_TIER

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
