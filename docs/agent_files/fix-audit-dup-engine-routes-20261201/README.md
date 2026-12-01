# U02 engine default routes and volley settings

Reconciled with #136 (D04) first: its routes and presets cleanup left the packaged `DEFAULT_ROUTES`, `DEFAULT_PRESETS` and the loader fallback in place, and the five pipelines still repeated the volley settings.

| Finding | Change | Checks |
| --- | --- | --- |
| [F-012](../chore-audit-20261201-0350/report.md#finding-f-012) | Deleted `_GEMINI`, `_CLAUDE`, `DEFAULT_ROUTES` and `DEFAULT_PRESETS` from `constants.py` and their merge in `llm/routes.py`. `load_registry`, `resolve_preset`, `allowed_presets` and `list_presets` now need a routes file (argument or `ROUTES_FILE`); `routes_path()` raises `ConfigError` when it is unset. The route and preset names a file uses are exactly what it defines. Engine tests (new `tests/conftest.py`, `helpers.config.ROUTES_FILE`) and the product API tests (`onolys/api/tests/conftest.py`) read `onolys/infra/staging/routes.yaml`; eval backend tests already set `ROUTES_FILE`. | Engine suite (1032 tests). Product API suite: same 813 passed as before; the 1216 errors need the Firestore emulator and are unchanged. Eval backend and core: only the 3 failures present on main (PDF CLI, console script). |
| [F-029](../chore-audit-20261201-0350/report.md#finding-f-029) | One default policy for `segment.volleys` in `constants.py` (3 words, 6 characters, break on a question). The step and `SegmentParams` default to it; the five evaluation pipelines use `- use: segment.volleys` with no `with:`. Overrides stay possible by naming a value. `segment_params` (read by eval's slot metrics) returns the same effective values. | New test: every shipped pipeline omits the knobs and `segment_params` equals `SegmentParams()`; step default and override test. Golden outputs unchanged. |

Engine version 0.11.0 (`engine-v11` changelog entry) and the root `uv.lock` relocked (rule 1).

Defaults taken: the staging routes file is the test source (its `default` preset runs Claude Sonnet, so tests that set an API key set `ANTHROPIC_API_KEY`); a routes file must define its own `default` preset (an unknown preset is an `InputError`, as before). Prod and eval already set `ROUTES_FILE`, so deployed behavior is unchanged. The staging and prod route duplication (F-016) stays for U05. No live calls or deploys.
