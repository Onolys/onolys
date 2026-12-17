# Engine changelog

## engine-v35 — 2026-12-17
- [Engine] The oneshot evaluations (`oneshot-single`, `oneshot-split`) declare `line_comparison: with_reasons`, so Eval scores their saved per-turn codes and shows their reasons in line comparisons.

## engine-v34 — 2026-12-11
- [Engine] The MITI evaluation declares a Jev clinician detection step for transcripts without a clinician assignment. Eval's standalone detection task uses the same detector and prompt with its selected chat or classifier route.

## engine-v33 — 2026-12-11
- [Engine] Offline input checks can validate coding readiness when the clinician speaker and change goal are known. Clinician detection shares its speaker selection with dataset preflight.

## engine-v32 — 2026-12-11
- [Engine] Emit rejected model replies and validation diagnostics when the staging deployment opts in.

## engine-v31 — 2026-12-10
- [Engine] Clinician detection accepts native classifier Decisions when explicitly selected. Chat models still return structured JSON, and both paths use the same role-blind opening turns and speaker mapping.
- [Protocol] The classifier receives the shared detection instructions without the chat output schema.

## engine-v30 — 2026-12-10
- [Engine] `Engine.detect_clinician` uses structured JSON on the cheap route to identify speaker A's role from the first 10 turns of the two speakers with the most words. It skips unknown speakers and maps A and B back to the original labels. It returns the clinician's label, speaker A's role and the model used. It raises `InputError` for fewer than two speakers. The stub client answers it too.
- [Protocol] New `instructions/detect_clinician.md` prompt for clinician detection.

## engine-v29 — 2026-12-09
- [Engine] New public `check_coded_span(span, audio_ms=None)` checks a coded span, and the recording it selects from, against the 25-minute limit without a transcript: `SessionTooLong` for an over-long time span or recording, `InvalidCodedSpan` for a time span that starts at or after the end of the recording. `Engine.check_input` measures the limit with the same function.

## engine-v28 — 2026-12-09
- [Engine] The coded portion is limited by time only: at most 25 minutes. The 6,000-word limit is removed (`MITI_MAX_CODED_WORDS` is no longer exported), and `SESSION_TOO_LONG_MESSAGE` names only the 25-minute limit.

## engine-v27 — 2026-12-07
- [Engine] Provider credit or quota exhaustion (HTTP 402, OpenAI `insufficient_quota`, Anthropic low credit balance) raises the new `LLMCreditsExhausted` and is never retried.

## engine-v26 — 2026-12-05
- [Engine] Tips pipelines keep up to 7 tips (`keep: 7`) and declare `show: 3`, how many the product displays. `Engine.tips_show` returns it; the loader rejects a `show` that is not an integer from 1 to `keep`. Stored reports keep all kept tips.

## engine-v25 — 2026-12-02
- [Engine] Group shipped configuration under `config/` and internal code under `implementation/`. Expose the allowed pipeline as `Engine.allowed_pipeline` and validate protocol and price files at load time.
- [Engine] Validate configured price rates before sending live model requests. Usage accounting keeps reported costs when rates are unavailable.

## engine-v24 — 2026-12-02
- [Engine] Export shared transcript limits, the session-too-long message, and model kinds. `Engine.line_comparison` exposes the line comparison mode declared in each pipeline.

## engine-v23 — 2026-12-02
- [Engine] Remove the unused combo add-on path. Shipped pipelines produce the same results.

## engine-v22 — 2026-12-01
- [Engine] Unknown-speaker warnings include the number of affected utterances in the report. The report omits raw warning details and turn IDs.

## engine-v21 — 2026-12-01
- [Engine] The public surface exports `MITI_MAX_CODED_MINUTES` (25) and `MITI_MAX_CODED_WORDS` (6,000), the coded-portion limits the input checks enforce. The product API serves them from here instead of keeping its own copy. Behavior is unchanged.

## engine-v20 — 2026-12-01
- [Engine] `Engine.requires_change_goal` tells callers whether a run needs a change goal; steps declare it with `@step(requires_change_goal=True)`. Eval's launch check uses it instead of looking for the removed `checks.change_goal` step, so launches again reject sources without a goal. Every evaluation requires one through the shared input checks.

## engine-v19 — 2026-12-01
- [Engine] One input-check block (`evaluations/shared/input_checks.yaml`, pulled in with `include:`) runs in every evaluation, with the mission limits: 25 minutes and 6,000 words (words checked first), short-session warning, change goal, minimum turns and language warning. `miti-jev` no longer caps at 20 minutes, and `oneshot-single` and `oneshot-split` now also reject too few turns and warn on short sessions and unvalidated languages. They check words before duration, as the other three do. `checks.portion_limits` loses `max_minutes` and `duration_first`; `checks.change_goal` is no longer a step.
- [Engine] `miti-jev` stays without `globals.cap` and a tips step by design: its globals come from classifier probabilities and carry empty `reason` and `evidence`, so there is nothing to cap against or to base tips on. This differs from the other evaluations and is recorded here and in the eval catalog.

## engine-v18 — 2026-12-01
- [Engine] The wheel ships only the runtime fixtures (`fixtures/evaluation/{transcript,miti_result,report_no_rating}.json`). Test data (goldens, synthetic sessions, expected and threshold files) moves to `onolys/engine/tests/fixtures/miti/`, and the schema writer is `onolys/engine/tools/write_schemas.py` instead of `__main__` blocks in `report/model.py` and `scoring/result.py`. Reports are unchanged.

## engine-v17 — 2026-12-01
- [Engine] `RunRequest.change_goal` is limited to `MAX_CHANGE_GOAL_CHARS` (4000); longer text is rejected, never truncated. The product API (rating card, session and run records) and eval's session records use the same cap.
- [Engine] Rule kinds register by name (`@rule_kind`) and steps declare their needs in `@step` metadata (`needs`, `segment`, `coder`, `check_with`); the loader and `Engine.load` no longer name steps. `llm.oneshot` takes its few-shot files in `with: fewshot`. The reflection judge's label choices come from the protocol's reflection group. Report output is unchanged.
- [Engine] Prompts, the report layout and the schemas that several evaluations use move to `evaluations/shared/`. The MITI Parts prompt is its own file with part-mode rules and no override add-on text (`combos/segment-parts.md` is removed); the shared opening line and the decision rules are protocol instruction files. Provider error text goes through one redaction pass.
- [Protocol] Split `coding_rules` into `coding_rules`, `decision_rules` and `coding_output_rules`; add `preamble` and `part_coding_rules` instructions. The volley prompts read the same except that the "prefer fewer splits" line sits with the splitting rule.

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
