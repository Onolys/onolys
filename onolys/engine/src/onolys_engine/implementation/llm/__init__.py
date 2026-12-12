"""Async LLM client used by every pipeline stage."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from ..utils.errors import ConfigError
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
from .models import find_model, load_models
from .routes import Route, check_api_keys, route_for_combo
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


def make_model_client(model_id: str, *, models_path: str | Path | None = None) -> LLMClient:
    """Create a client bound to a single catalog model and its default reasoning effort."""
    provider, _, tier = model_id.partition("/")
    model = find_model(load_models(models_path), provider, tier)
    if model is None:
        raise ConfigError(f"unknown model {model_id!r}")
    effort = model.tiers[tier].default_effort
    route = route_for_combo(Route(litellm_id=model_id), model, tier, effort)
    return make_client(LLMConfig(routes={model_id: route}))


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
    "make_model_client",
    "send_cached",
    "send_json",
    "to_provider_schema",
]
