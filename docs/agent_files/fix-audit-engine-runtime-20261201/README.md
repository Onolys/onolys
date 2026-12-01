# D04 engine routes and inactive runtime paths

| Finding | Change | Checks |
| --- | --- | --- |
| [F-068](../chore-audit-20261201-0350/report.md#finding-f-068) | Remove route aliases and the `miti_code`, `miti_globals`, `tips` and `oneshot` routes from the loader, staging routes and docs. Every step already sends the run's tier. | Route tests resolve `cheap`, `mid` and `strong`, route overrides and preset overlays. The eval config test checks the three tiers and the forced-failure presets. |
| [F-069](../chore-audit-20261201-0350/report.md#finding-f-069) | Remove `LLM_RESPONSE_FORMAT`, `LLM_RECORD`, `LLMConfig.llm_mode` and `fixture_dir`. `make_client` builds the live client; tests build `FixtureClient` directly, which no longer records. Drop the unused CI record variables and the local-setup and pre-release record steps. | Client tests cover the API-key check and fixture replies. The fixture-driven MITI, one-shot, parts and classifier runs pass unchanged. |
| [F-142](../chore-audit-20261201-0350/report.md#finding-f-142) | Delete `State.coverage`, the metrics stages and counters, the `default` global source, the `coded_window` warning, the unreachable duration limit, the `locate` hint, `formulas.check`, unused report config keys, the `llm.oneshot` one-value parameters, the unused preset fallbacks, the unused dev dependency, orphan comments and fixture history notes. Rename the fixture result's routes to `mid`. | Result and report schemas validate their fixtures. Warning codes, locate, formulas, spans and report config tests cover the retained behavior. |

Defaults taken: a preset that is not defined is an `InputError` (the default preset is always defined, so no fallback remains); the coverage-gap warning still uses the word-coverage helper, computed where it is raised. The web report sample lists the three tier names. Engine v0.10.0 is relocked.

Engine, eval core and eval config tests ran locally. The product API emulator, eval backend and web jobs run in GitHub CI.
