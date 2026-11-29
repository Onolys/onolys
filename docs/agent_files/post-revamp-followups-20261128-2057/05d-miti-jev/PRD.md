---
status: draft
summary: New eval-only evaluation `miti-jev`: `segment.parts` + `code.jev` (one TypeSafe Jev `choice` per part, 11 labels) + `jev.rate_globals` (one request, 4 five-level questions), called through LiteLLM's existing `decisions` API; adds `kind: chat | classifier` to models.yaml, a `decide` seam on the LLM client, report `classifier` probabilities block, LiteLLM bump, and the eval wiring.
date: 2026-11-29
---
# PRD: 05d `miti-jev` evaluation

Repo/branch: Onolys/onolys `feat/miti-jev` (engine; off main after SP05c) then Onolys/onolys-eval `feat/miti-jev-eval` (after the engine PR merges) · Depends on: 05c (part mode, `Instance`-per-part builder, `LINE_EVALUATIONS`, report `evaluations:` list, engine pin bump), 05b (`segment.parts`, `combos.yaml`, `Combo.check_kind`), 05a (slot metric), 04 (Global/line views), 01 (version rule) · Owns: onolys `engine/pyproject.toml` + `uv.lock` (litellm), `engine/src/onolys_engine/{llm/{types,litellm_client,fixture_client,models,routes}.py, steps/{jev_code,jev_globals}.py (new), combos/combos.yaml, loader.py (kind rule), report/model.py + schemas (classifier block), protocols/miti-4.2.1/protocol.yaml (levels), evaluations/miti-jev/*}`, `infra/models.yaml`, CHANGELOG, pyproject minor; eval `config/models.yaml`, `backend/prices.yaml`, `core/.../constants.py`, `backend/.../{catalog.py, runs/create.py, scheduler/routes.py, reports_routes.py (reasons gate), reports/miti.yaml (list entry)}`, `web/src/NewRun.tsx` + `matrix.ts` (kind filter), `web/src/compare/{GlobalView,line/LaneTable}.tsx` (no-reason branch), `infra/isolated-environment/variables.tf` (secret map), pin. Does not own: splitter (05b), part-mode llm coder (05c), product api/web.

## TL;DR
LiteLLM already ships a TypeSafe/Jev route (`litellm.adecisions`, provider `typesafe`, choice answers with per-label probabilities), so no HTTP client is written (rule 17). We add one thin `decide` method beside `send`, two steps that build `choice` questions from `protocol.yaml`, a `kind` column so chat steps never meet Jev, and a `classifier` block in the report that keeps every probability. Everything after coding (merge per volley, rules, counts, formulas, report) is shared with `miti`/`miti-parts`. No reasons, no tips.

## Problem
| Gap | Evidence |
|---|---|
| No classifier path: client only does chat `send` with a JSON schema | `[verified: llm/types.py LLMClient.send; litellm_client.py _once -> litellm.acompletion]` |
| Models carry no kind; a Jev model would be selectable for chat stages | `[verified: llm/models.py Model has no kind; catalog.py /options lists all models]` |
| Global level text is prose inside `definitions/*.md`, not data | `[verified: definitions/cct.md "Anchors (manual pp. 5-6): 1 ... 5 ..."; protocol.yaml scale only min/max/default]` |
| Eval persists only the report, so probabilities need a report field | `[verified: cell_worker.py stores result.output + run_info; artifacts dropped]` |
| `check_kind` has no caller | 05b R7 |

## LiteLLM: what exists vs unverified
| Item | Status |
|---|---|
| `litellm.adecisions(model, input, questions, api_key, api_base, timeout, num_retries?)` + sync `decisions` | `[verified: litellm 1.111.0 site-packages litellm/decisions/main.py]` |
| TypeSafe provider: key env `TYPESAFE_API_KEY`, base `https://api.typesafe.ai`, input limits 65536 request / 32768 per question tokens | `[verified: llms/typesafe/decisions/transformation.py]` |
| Request: `input` str, `questions=[{type:"choice", name, instructions, choices:[{value, description}]}]` (2-255 choices) | `[verified: types/decisions.py OpenAIChoiceQuestion]` |
| Reply: `answers[i]` `{choice, probabilities:[{value, probability}], confidence}`; `usage.input_tokens/output_tokens`; cost from cost map | `[verified: types/decisions.py OpenAIChoiceAnswer/OpenAIDecisionUsage; cost_calculator.py:675]` |
| Cost map ids `typesafe/jev-1.13.0`, `jev-1.14.0` (newest, $0.042/1M in, 0 out), `jev-latest`, `jev-preview` | `[verified: model_prices_and_context_window_backup.json]` |
| Latest LiteLLM on PyPI | 1.111.1 `[verified: pypi.org/pypi/litellm/json 2026-11-29]`; eval locks 1.111.0, onolys 1.110.2 |
| Router `adecisions` with a deployment alias, `num_retries` honoured by `adecisions` | UNVERIFIED (no key, nothing run); see O1 |
| Real probabilities, latency, rate limits, accuracy on MI text | UNVERIFIED; first run is the test |

## Goals / Non-Goals
Goals: brainstorm 5d as locked; fail loudly on a bad part; keep probabilities. Non-goals: cascade, spike, reasons/tips, examples in labels, long-context headers, Jev in product, `score`-type questions (choice is locked), per-run override of context sizes, migration of old runs.

## Requirements
**R1 LiteLLM + Jev pin.** Bump `litellm` to 1.111.1 (or newer at build) in engine + eval lock; run engine LLM tests. Jev id = newest in the bundled cost map at build time (today `jev-1.14.0`; check docs.typesafe.ai/models; if newer than the map, bump LiteLLM again). Never `jev-latest`/`jev-preview` (moving target breaks the version rule).
**R2 `kind` in models.yaml.** `Model.kind: "chat" | "classifier"`, required, loader error otherwise; both yaml copies updated (they are byte-identical today `[verified: diff]`). New entry: `typesafe` / label `TypeSafe Jev` / provider `typesafe` / `api_key_env: TYPESAFE_API_KEY` / `kind: classifier` / `caching_mode: none` / `supports_temperature: false` / `context_tokens: 65536` / `max_output_tokens: 1024` (unused) / `max_concurrency: 25` / tier `jev-1.14.0: {efforts: [none], default_effort: none}`. `max_concurrency` is a new optional per-model field (any kind); `route_for_combo` applies it when set, and for `classifier` does not add `reasoning_effort`. `_llm_override` (LLM_PROVIDER/MODEL) rejects a classifier. `/options` returns `kind` per model.
**R3 Seam.** `LLMClient.decide(req: DecisionRequest, metrics) -> DecisionResult`. `DecisionRequest{model(route alias), input:str, questions:[{name, instructions, choices:[(value, description)]}], unit, deadline}`; `DecisionResult{answers:{name:{choice, probabilities:{label:p}}}, usage, latency_ms, model, attempts}`. `LiteLLMClient.decide` calls `litellm.adecisions` (via the shared Router when injected), passes `timeout` and `num_retries=route.max_retries` exactly like `_kwargs`, runs under the same per-route semaphore (`max_concurrency`) and run deadline, records `Usage` in `MetricsCollector`. Unlike `send` there is no output-schema retry: a reply missing the question, a label outside the asked set, or empty probabilities raises `LLMBadOutput` (retried once, then `StepFailed`). `FixtureClient.decide` answers from `replies(req)` (scripted tests, no recorded goldens). Usage: `input_tokens/output_tokens` from `usage`, cost from `litellm.completion_cost` else `None` (eval `prices.yaml` then prices it, R9).
**R4 `code.jev` step** (`@step("code.jev", reads={"parts","turns","request"}, writes={"instances","classifier"})`, `with: {context_before: 4, context_after: 2}`). One `decide` per part, all started together (the route semaphore, 25, is the only parallelism gate; no second `parallel` key). Request per part: `input` = the selected-span turns from `context_before` turns before to `context_after` after the part's turn, both speakers counted, one line each `Clinician|Client: text`, the part wrapped `[[...]]` inside its turn; one `choice` question `code`; labels = the 10 count ids + `none`; descriptions = each item's `definition` text (examples NOT sent), `none` = fixed text in `evaluations/miti-jev/prompts/code.md` along with the question wording (template read through `read_prompt` so it is hashed into `run_info.prompt_hashes`). Winner = highest probability (ties: first in protocol order); `none` -> uncoded. One failed part (after LiteLLM retries and R3's one bad-output retry) raises `StepFailed`; sibling tasks are cancelled (TaskGroup): the whole session/cell fails, owner rule. Each part -> `Instance` via 05c's part-instance builder (imported, not copied; `rationale=""`).
**R5 `jev.rate_globals` step** (writes `scores`, `poor_practice`, `classifier`). One `decide` with the whole selected-span transcript (`Speaker: text`, change goal prepended) and 4 `choice` questions named by global id; labels `"1".."5"`, descriptions from new protocol data `levels` (R6); instructions = the item's definition. Winner = highest-probability level. `GlobalScore(score=level, source="model", raw_score=level, reason="", evidence=[])`; `poor_practice[id]=False` (so `globals.cap` is omitted from the pipeline; no evidence quotes, so no `insufficient_evidence` warnings). Pipeline adds `checks.duration_max {minutes: 20, severity: error}` (stated bound; longer fails clearly instead of a TypeSafe 400).
**R6 Protocol `levels`.** Each of the 4 globals in `protocol.yaml` gains `levels: {1: ..., 5: ...}` (text lifted from the definition's Anchors sentence). Definitions stay untouched (miti request hashes unchanged). A unit test asserts each level text appears in its definition's anchors (single mechanical sync). `[Protocol]` changelog line.
**R7 Combos + load rules.** `combos.yaml`: `parts + code.jev` -> `active`, `model_kind: classifier`; `parts + llm.code_batches` -> `chat`; `volley + llm.code_batches`, `volley + llm.oneshot` -> `chat` (05b put `any`). New load rule: a pipeline whose row is `classifier` may contain `jev.*` but no `llm.*` step; a `chat` row may not contain `jev.*`. `evaluations/miti-jev/pipeline.yaml` = checks, `prepare.*`, `segment.volleys`, `segment.parts`, `code.jev`, `jev.rate_globals`, `segment.split_on_reflection`, `rules.apply`, `score.count`, `score.formulas`, `aggregate.runs`, `report.build` (layout `../miti/report.yaml`, no `llm.tips`; `report.build` already yields `tips: []` when none `[verified: steps/report.py:236]`, usage of the tips split is empty).
**R8 Report `classifier` block + missing text.** `Report.classifier: {parts:[{id, turn_id, start, end, label, probabilities:{label:p}}], globals:{gid:{label, probabilities}}} | null`, built from the representative run (`miti-jev` uses `n_runs: 1`; eval repeats are separate cells). null for other evaluations. Regenerate `report.schema.json`, `web/src/api/report.d.ts` (`check:api`), and the SP01 fixture list (they gain `"classifier": null`). Missing text decisions:
| Consumer | With `rationale=""`, `reason=""`, `tips=[]` |
|---|---|
| `rules.apply`, `score.count`, `formulas`, `aggregate.runs` | never read text `[verified: steps/score.py]`; unchanged |
| `report.build`/`explain` | skip empty reason (`if reason:`); `tone.lint` skipped; no warnings `[verified: scoring/compare.py:83, report.py:104,122]` |
| Report schema | `rationale: str`, `reason: str|None` already allow empty; `tips: list` allows `[]`; no optionality change except new `classifier` |
| Eval `parse_report` | `rationales` "" and empty `tips`/reasons parse fine; no change in core |
| Eval views | New `constants.EVALUATIONS_WITHOUT_REASONS = ("miti-parts", "miti-jev")`: `session_lanes` omits `reasons`, `LaneTable`/`LineFilters` hide the "Show reasons" switch and cells for them, Global view shows scores only and "no reasons or tips for this evaluation". Replaces SP04's "reason withheld" for these engines (SP04 R8 would otherwise print it for every empty rationale; 05c R9 assumed nothing is printed) |
**R9 Cost/usage.** Each decision is one metrics record (`unit="jev-part"` / `"jev-globals"`), so `run_info.usage.calls` = parts + 1 and tokens/cost flow to the cell `usage` unchanged. Add `typesafe/jev-1.14.0` to eval `backend/prices.yaml` (input 0.042/M, output 0, source = LiteLLM cost map, dated). Cost estimate ~ session tokens x ~2k label text x parts, i.e. cents per session `[estimate]`.
**R10 Concurrency.** Per call chain: route `max_concurrency` 25 (R2) inside one cell; across cells the existing `EVAL_MAX_PER_PROVIDER` (default 2, provider = `typesafe`, own bucket `[verified: scheduler/plan.py provider_of]`) -> at most ~50 calls in flight. No new knob; TypeSafe rate limits unknown (O2).
**R11 Run-path kind check.** Eval `create_run` resolves each selected engine's combo (`Engine.load(name).combo`, small accessor) and calls `combo.check_kind(model.kind)` for every engine x selected model; any mismatch -> 422 `model_kind_mismatch` naming the pair (mixed chat+classifier launches are rejected, not silently dropped; compare across runs via SP03). `/options` adds per-engine `model_kind`; `NewRun` filters/disables models of the wrong kind for the selected engines. Reruns use saved combos, same check.
**R12 Eval wiring (after engine merge).** `EVALUATION_IDS += "miti-jev"`, `LINE_EVALUATIONS += "miti-jev"`, `reports/miti.yaml evaluations:` += `miti-jev`, pins bumped, `TYPESAFE_API_KEY = "typesafe-api-key"` added to the `llm_secrets` map `[verified: infra/isolated-environment/variables.tf:57-61]`. Line/slot metrics already work (instances carry `turn_id`).
**R13 Release.** Engine version = the next engine version at merge time (engine-v(N+1), pyproject `0.(N+1).0`; rebase if another engine PR lands first). `[Engine]`: LiteLLM bump, `decide` seam, `kind`/`max_concurrency`, `code.jev`, `jev.rate_globals`, `miti-jev`, report `classifier`; `[Protocol]`: global `levels`. `miti`, `miti-parts`, `oneshot-*` request hashes unchanged.

## Architecture
```
miti-jev: prepare/checks(<=20min) -> segment.volleys -> segment.parts
  code.jev: per part -> decide(choice: 10 codes + none, ctx 4 before/2 after) x ~N parallel (route semaphore 25)
  jev.rate_globals: 1 decide(whole transcript, 4 choice questions 1-5)
  -> split_on_reflection -> rules.apply -> score.count -> formulas -> aggregate -> report.build(classifier block)
LLMClient: send (chat)   decide (classifier) -> litellm.adecisions -> TypeSafe
eval: models.kind + engine combo -> check_kind (422) ; EVALUATIONS_WITHOUT_REASONS gates reason UI
```

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Client | LiteLLM `adecisions`, thin `decide` seam | Own HTTP client; abuse `acompletion` | Rule 17; library has it, with probabilities and cost |
| 2 | Question style | `choice` (locked) | `score` type for globals | Owner locked; "highest-probability level wins" is a choice rule |
| 3 | Globals step name | `jev.rate_globals` | `code.jev_globals` | 05b R5 counts `code.*` steps as coders; two would fail load |
| 4 | Level text | Structured `levels` in protocol.yaml + sync test | Parse the Anchors prose; copy in eval | Rule 17 spirit; no hash change to definitions |
| 5 | Probability storage | Report `classifier` block | Separate blob via eval; `Instance` field | Eval stores only the report; `none` parts have no instance; one doc, delete/compare unchanged |
| 6 | Parallelism | Route `max_concurrency` from models.yaml | `parallel` step key | One gate; step key would be a second, lower-bounded cap |
| 7 | Efforts | `[none]` | Make efforts optional | No loader/picker change; combo key `typesafe/jev-1.14.0/none` |
| 8 | Mixed kinds in one run | Reject 422 | Skip invalid pairs | No silent holes; SP03 compares across runs |
| 9 | No reasons UX | `EVALUATIONS_WITHOUT_REASONS` constant | Infer from empty text | Distinguishes by design from tone-withheld |
| 10 | Failure | Any part fails -> cell fails; re-run whole run | Partial/none-fill | Owner rule |

## Manual steps (owner-only)
- Create a TypeSafe account/API key; put it in Secret Manager as `typesafe-api-key` (eval staging/prod environments). Agent wires the map and Terraform plan/apply per the revamp rule.

## Risks / Open Questions
- [OPEN] O1: Router/`num_retries` behaviour of `adecisions` is unverified. Default: call module-level `litellm.adecisions` directly with `api_key` from the route env and `num_retries`; use the shared Router only if a test with a stub transport proves aliasing works.
- [OPEN] O2: TypeSafe rate limits and real latency. Default: 25 per cell, 2 cells; lower `max_concurrency` in models.yaml after the first staging run if 429s appear (LiteLLM retries absorb them).
- [OPEN] O3: Adding `classifier` makes the product report schema and web types change for an eval-only field. Default: accept (regen + `check:api`); alternative is a second blob in eval, costlier.
- [OPEN] O4: Representative-run only when `n_runs>1`. Default: `miti-jev` pins `n_runs: 1`; larger values ignored for the block.
- [OPEN] O5: Jev prompt wording (question text, `none` description) is a first draft; accuracy is unknown (research: weak on fine-grained labels `[brainstorm research]`). Default: ship, read numbers, then edit wording with a changelog bump.
- [RESOLVED: SP05c builder] Part to `Instance` mapping reused; if 05c left it private, 05d extracts it to a shared function.
- [DEFERRED] Showing probabilities; Jev tips; cascades; `jev-latest`.

## Acceptance Criteria
Engine:
- `load_models` rejects missing/invalid `kind`; `typesafe` loads; `route_for_combo` gives the classifier route `max_concurrency 25` and no `reasoning_effort`; `LLM_PROVIDER=typesafe` rejected.
- `FixtureClient` scripted tests: `code.jev` makes one request per part with exactly 11 labels, no examples in descriptions, context 4 before/2 after across both speakers, part wrapped `[[ ]]`; picks max probability (tie rule); `none` -> uncounted; a missing/unknown label retries once then `StepFailed` and cancels siblings; failure fails the run.
- `jev.rate_globals`: one request, 4 questions, labels `1..5`, scores stored, no reason/evidence, no cap; level-text sync test passes.
- `miti-jev` runs end to end: report validates, `tips == []`, reasons empty, `classifier.parts` has an entry for every part incl. `none`, probabilities sum ~1; usage records = parts + 1; >20 min session fails the check.
- Combos: `parts + code.jev` loads; `llm.*` step in a classifier pipeline, or `jev.*` in a chat pipeline, raises `ConfigError`; `check_kind` mismatches raise.
- `miti`, `oneshot-*`, `miti-parts` golden/equivalence tests pass except the documented `"classifier": null` fixture regen; CHANGELOG test passes at the new engine-v(N+1).
Eval:
- Create run with `miti-jev` + chat model -> 422 `model_kind_mismatch`; `miti` + `typesafe` -> 422; `miti-jev` + `typesafe` accepted; `/options` shows kind; picker disables wrong-kind models.
- `miti-jev` fixture report: line and slot metrics return numbers, `no_line_output` false, lanes/Global view show codes and scores with no reason UI; cost estimate uses `prices.yaml`.
- Owner click-through on staging after the key exists: one session run completes, usage shows `typesafe/jev-1.14.0`.
