# Model client

**Audience:** maintainers and coding agents.

Engine steps request a model route with `LLMClient.send` through the shared call helpers. The request includes a response model or schema and can specify a unit, token limit, or deadline. The client returns a parsed value with model, usage and timing data. [Client contract](../../../onolys/engine/src/onolys_engine/implementation/llm/types.py)

## Routes and presets

A route holds the model identifier, credential variable name, structured output and cache settings, limits, timeouts and retry behavior. The registry reads `ROUTES_FILE` and layers environment route fields over the shared route file. Model-specific environment overrides apply before the preset overlay. The registry validates a provider/model pair and checks any `LLM_EFFORT` override against each effective text route. [Registry implementation](../../../onolys/engine/src/onolys_engine/implementation/llm/routes.py) · [Model catalog](../../../onolys/infra/models.yaml)

The [staging routes](../../../onolys/infra/staging/routes.yaml) use Claude for the product text routes. The [production routes](../../../onolys/infra/prod/routes.yaml) override cheap, mid and strong to Claude Sonnet 5.5 (`anthropic/claude-sonnet-5-5`) over the shared Gemini base, like staging. The eval picker resolves its own combination of model, tier and effort against the same catalog. [Shared route defaults](../../../onolys/infra/routes-base.yaml)

## Calls and replay

The LiteLLM implementation handles structured replies, per-route concurrency and bounded retries. A request deadline limits retries and timeouts. Route settings control cache mode, including ephemeral prompt prefix blocks when supported by the provider. [LiteLLM implementation](../../../onolys/engine/src/onolys_engine/implementation/llm/litellm_client.py)

Fixture clients replay stored replies and raise `FixtureMiss` when the expected reply is missing. The engine package ships a synthetic session for offline replay. For fixture maintenance and live checks, see the [engine guide](../../../onolys/engine/README.md) and [latency guide](../testing/latency.md).
