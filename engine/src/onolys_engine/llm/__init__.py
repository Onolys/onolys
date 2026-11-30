"""Async LLM client used by every pipeline stage."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from onolys_engine.constants import RECORD_ENV

from .config import LLMConfig
from .errors import FixtureMiss, LLMBadOutput, LLMError, LLMRateLimited, LLMTimeout, LLMUnavailable
from .fixture_client import FixtureClient
from .litellm_client import LiteLLMClient
from .routes import check_api_keys
from .schema import to_provider_schema
from .send import send_cached, send_json
from .types import (
    DecisionAnswer,
    DecisionQuestion,
    DecisionRequest,
    DecisionResult,
    LLMClient,
    LLMRequest,
    LLMResult,
    Message,
    MetricsCollector,
    Usage,
)

if TYPE_CHECKING:
    from litellm import Router


def make_client(
    settings: LLMConfig, *, replies: Callable[[LLMRequest | DecisionRequest], Any] | None = None,
    router: Router | None = None,
) -> LLMClient:
    """`fixture` and `stub` replay recorded replies; `live` calls the models (and, with env
    LLM_RECORD=1, records every reply under the fixture dir for later replay).
    An injected Router owns its credentials and uses request route names as deployment aliases."""
    if settings.llm_mode in ("fixture", "stub"):
        return FixtureClient(settings.fixture_dir, replies=replies)
    client = LiteLLMClient(settings, router=router)
    if router is None:
        check_api_keys(client.routes)
    if os.environ.get(RECORD_ENV) == "1":
        return FixtureClient(settings.fixture_dir, inner=client)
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
