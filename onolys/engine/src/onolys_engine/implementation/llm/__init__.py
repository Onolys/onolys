"""Async LLM client used by every pipeline stage."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .calls import send_cached, send_json
from .errors import (
    FixtureMiss,
    LLMBadOutput,
    LLMCreditsExhausted,
    LLMError,
    LLMRateLimited,
    LLMTimeout,
    LLMUnavailable,
)
from .fixture_client import FixtureClient
from .litellm_client import LiteLLMClient
from .routes import check_api_keys
from .schema import to_provider_schema
from .types import (
    DecisionAnswer,
    DecisionQuestion,
    DecisionRequest,
    DecisionResult,
    LLMClient,
    LLMConfig,
    LLMRequest,
    LLMResult,
    Message,
    MetricsCollector,
    Usage,
)

if TYPE_CHECKING:
    from litellm import Router


def make_client(settings: LLMConfig, *, router: Router | None = None) -> LLMClient:
    """The live client over the configured routes; tests build a `FixtureClient` directly.
    An injected Router owns its credentials and uses request route names as deployment aliases."""
    client = LiteLLMClient(settings, router=router)
    if router is None:
        check_api_keys(client.routes)
    return client


__all__ = [
    "DecisionAnswer",
    "DecisionQuestion",
    "DecisionRequest",
    "DecisionResult",
    "LLMConfig",
    "FixtureClient",
    "FixtureMiss",
    "LLMBadOutput",
    "LLMClient",
    "LLMError",
    "LLMCreditsExhausted",
    "LLMRateLimited",
    "LLMRequest",
    "LLMResult",
    "LLMTimeout",
    "LLMUnavailable",
    "LiteLLMClient",
    "Message",
    "MetricsCollector",
    "Usage",
    "make_client",
    "send_cached",
    "send_json",
    "to_provider_schema",
]
