# U06 eval price estimates and dataset metadata

Built on U02 (#147). Part of the combined audit PR.

| Finding | Change | Checks |
| --- | --- | --- |
| [F-060](../chore-audit-20261201-0350/report.md#finding-f-060) | One price source (`onolys/infra/prices.yaml`) and one resolver in the engine: `onolys_engine.llm.prices` (`PriceBook`, `CostEstimate`, `resolve_cost`). `litellm_client` uses LiteLLM's reported cost first, else the shared rates; eval's `metrics/prices.py` and the backend `PriceBook` subclass are deleted; `scheduler/state.py` and `costs.py` use the engine resolver. Unknown rates stay `None`. Engine v12, changelog, relocked `uv.lock`. | New parity test (engine usage, scheduler `_cost`, report `estimate_route_cost` agree for a priced and an unpriced model); engine suite (1038 pass), eval core metrics/summary, eval backend persistence/catalog/compare. |
| [F-146](../chore-audit-20261201-0350/report.md#finding-f-146) | `DatasetMetadata` is built with `create_model` from `DatasetManifest.model_fields` plus `session_count`; `builder.py` imports `COUNT_IDS`/`GLOBAL_IDS` from `onolys_eval.gold`. | Existing catalog tests and compare fixture drift test. |

Defaults taken: the resolver lives in the engine (eval already depends on it; the reverse is impossible). `PRICES_FILE` is optional for the engine client (unset = no token-rate fallback) and still required by the eval backend (`PriceBook.from_yaml()` raises `ConfigError`). Product API does not yet ship prices.yaml, so its cost stays LiteLLM-only. No cloud calls.
