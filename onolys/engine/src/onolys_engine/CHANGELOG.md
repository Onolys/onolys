# Engine changelog

## engine-v16 — 2026-12-01
- [Engine] The package root exports `Engine`, types and errors only. Step and scoring helpers that eval rebuilds pipelines from (`build_volleys`, `segment_params`, `merge_codes`, `select_turns`, `evaluate`, `label_for`, route and model loaders, `RoleTurn`, `SegmentParams`) move to the named set in `onolys_engine.support`. Unused exports `Volley`, `ProtocolInfo`, `StageStatus` and `LLMClient` are removed. Reports are unchanged.

## engine-v15 — 2026-12-01
- [Engine] Keep the tips fallback for transient provider failures and exhausted bad-output retries. Let permanent provider, configuration and programming errors fail the run.
- [Engine] Warn when the reflection judge omits an item or a replacement reason is shortened. Reject malformed few-shot examples with their file and example number. Record fixture routes explicitly and use the shared price resolver when LiteLLM has no pricing entry.

## engine-v14 — 2026-12-01
- [Engine] All five pipelines use shared coded-portion and change-goal checks. MITI, MITI Parts and Jev share the short-session, turn-count and language checks. The duration limits, error order and warnings are unchanged.

## engine-v13 — 2026-12-01
- [Engine] A routes file may name a shared base with `extends: <relative path>`. The file's route entries are laid over the base entry of the same name field by field, and its presets replace base presets of the same name; the base may not extend another file. `onolys/infra/routes-base.yaml` holds the shared Gemini routes and the `default` and `claude` presets for prod and staging.

## engine-v12 — 2026-12-01
- [Engine] Cost comes from one resolver: LiteLLM's reported cost first, else the token rates in `PRICES_FILE` (`onolys/infra/prices.yaml`). A model without explicit rates stays unpriced (`null`), never free. `PriceBook`, `CostEstimate` and `resolve_cost` are public; eval's backend and metrics use them instead of their own copies.

## engine-v11 — 2026-12-01
- [Engine] A routes file is required: `load_registry`, `resolve_preset`, `allowed_presets` and `list_presets` raise `ConfigError` when neither the argument nor `ROUTES_FILE` names one. The packaged default routes and the `claude` preset (`DEFAULT_ROUTES`, `DEFAULT_PRESETS`) are removed; `onolys/infra/<env>/routes.yaml` is the one source, and a file defines every route and preset it uses (including `default`).
- [Engine] `segment.volleys` has one default policy (3 words, 6 characters, break on a question) in `constants.py`; the five evaluation pipelines no longer repeat it, and `SegmentParams` and `segment_params` return the same effective values.

## engine-v10 — 2026-12-01
- [Engine] Remove route aliases, the retired `miti_code`, `miti_globals`, `tips` and `oneshot` routes, and the `LLM_RESPONSE_FORMAT` and `LLM_RECORD` settings. `LLMConfig` has no `llm_mode` or `fixture_dir`; `make_client` always builds the live client and tests build `FixtureClient` directly, which no longer records. Presets must exist: the default preset is always defined and an unknown preset is an `InputError`.
- [Engine] Remove the never-emitted `coded_window` warning and `default` global source from the result and report schemas, the unused `State.coverage`, metrics stages and counters, the `locate` hint, `formulas.check`, unused report config keys (`headline`, `max_instances_shown`, section `enabled`), and the `llm.oneshot` `on_bad_output` and `addon` parameters.
## engine-v9 — 2026-12-01
- [Engine] The report contains MITI scores, evidence, tips and method. Remove clinician-comparison fields and seed provenance from the report and result contracts.

## engine-v8 — 2026-12-01
- [Engine] `models_path` and `load_models` no longer fall back to a working-directory-relative `infra/staging/routes.yaml`; with no `MODELS_FILE`, routes file argument or `ROUTES_FILE` they raise `ConfigError`.

## engine-v7 — 2026-11-30
- [Engine] Require LiteLLM 1.111.0 or later and add classifier decisions to the LLM client. Model capabilities distinguish chat and classifier routes and support a per-model concurrency limit. The miti-jev evaluation uses code.jev to classify transcript parts and jev.rate_globals to rate the four MITI globals. Its report includes classifier decisions and probabilities.
- [Protocol] Store global rating anchors in the protocol levels and render them into the definitions.

## engine-v6 — 2026-11-30
- [Engine] llm.judge_reflections step: after coding, one call re-decides Simple vs Complex Reflection for every utterance coded as a reflection, from the client's words before it, the clinician's turn and the client's reply; it only switches sr <-> cr. The miti pipeline runs it before segment.split_on_reflection.
- [Protocol] instructions/reflection_rules.md: the manual's complex-reflection markers (p. 21), the sr default when undecided (p. 22) and the manual's SR/CR examples (pp. 21-22), quoted.

## engine-v5 — 2026-11-30
- [Engine] Add the miti-parts evaluation and part-ID coding in llm.code_batches.
- [Engine] Fail the miti-parts session when a repeated run exhausts its coding retries.
- [Engine] Require a batch mapping keyed by volleys or parts.
- [Engine] Ignore uncoded instances when splitting volleys on reflections.
- [Protocol] Add segment-parts.md and generate part-ID few-shot replies from existing examples.

## engine-v4 — 2026-11-30
- [Engine] public MAX_CHANGE_GOAL_CHARS (4000)

## engine-v3 — 2026-11-29
- [Engine] segment.parts step
- [Engine] combos table + pipeline load check (segment x coder)
- [Engine] public build_volleys, merge_codes, segment_params

## engine-v2 — 2026-11-29
- [Engine] Report no longer carries method.citation or not_official_miti_coding; checks.client_speaks_first and the reflection_before_client_speech warning removed.
- [Engine] Method limits no longer end with the not-official-coding line; limits are exactly the report.yaml list.

## engine-v1 — 2026-11-29
- [Engine] Baseline: revamp engine (tag engine-v1).
