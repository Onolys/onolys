---
status: draft
summary: New eval-only evaluation `miti-parts` (segment.parts + llm.code_batches in part mode, frontier LLM codes numbered parts as {id, code}); engine PR extends the existing step and flips the combos row, eval PR registers the id, extends the line-output gate and bumps the engine pin.
date: 2026-11-29
---
# PRD: 05c `miti-parts` evaluation

Repo/branch: Onolys/onolys `feat/miti-parts` (engine, off main after SP05b) then Onolys/onolys-eval `feat/miti-parts-eval` (after the engine PR merges; needs SP05a) · Depends on: 05b (`segment.parts`, `Part`, combos table, `segment-parts.md` draft), 05a (slot metric, `turn_id` requirement), 02 (`reports/miti.yaml` `evaluations:`), 03 (evaluation type = run field), 01 (CHANGELOG rule) · Owns: onolys `engine/src/onolys_engine/{steps/llm_code.py, steps/replies.py, combos/combos.yaml + segment-parts.md, evaluations/miti-parts/*, evaluations/miti/pipeline.yaml + oneshot-split/pipeline.yaml (batch syntax only), protocols/miti-4.2.1/fewshot/code-parts.json}`, CHANGELOG, pyproject; eval `core/.../constants.py`, `core/.../metrics/lines.py` (gate), `backend/.../reports/miti.yaml` (one list entry), pin in `pyproject.toml` + `uv.lock`, tests. Does not own: splitter (05b), slot metric (05a), Jev (05d), product api/web.

## TL;DR
`miti-parts` = `miti` with the volley coder swapped for a part coder: the model sees a transcript whose clinician parts carry ids (`p12.3`) and returns `{id, code}` per part. No quotes to locate, so no drop rate; wrong ids retry then fail the whole session. After coding, everything is the existing MITI machinery (`split_on_reflection`, `rules.apply`, `score.count`, globals, tips, `report.build`). Eval gets one new evaluation id; line view and the per-slot metric work because every counted instance keeps `turn_id`.

## Problem
- No evaluation uses parts; 05b ships the splitter and a `planned` combos row only. [verified: 05b PRD R4]
- `llm.code_batches` is quote/volley shaped: reply `volleys[].utterances[{quote,code,rationale}]`, batch = int|`all` volleys. [verified: `steps/llm_code.py` `code_batches`, `replies.py:make_code_response_model`]
- Eval hardcodes the id list and the line gate: `EVALUATION_IDS = (miti, oneshot-single, oneshot-split)`; `no_line_output` treats every engine `!= DEFAULT_EVALUATION` as no line output. [verified: `constants.py:4`, `metrics/lines.py:81-85`]

## Goals / Non-Goals
Goals: run `miti-parts` from the launch form; compare per human-coded turn (existing `line_*`) and per slot (05a) against `miti`; fail clearly when ids are wrong.
Non-goals: Jev (05d); run-level override of `batch` (YAML-only setting); quote fallback; reasons per part (see O1); any product change; migration of old runs.

## Requirements
**R1 Extend `llm.code_batches`, no new step.** Mode comes from the load-checked combo (`segment.parts` present => part mode), not from a new YAML key (single source: 05b R5). Shared: warm-first-batch + fan-out, prompt-cache prefixes, context turns, `send_cached`, `BAD_OUTPUT_RETRIES`, halving, `StepFailed`, `apply_codes`. Mode-specific: batch building, `_render_batch`, response model, decoder. `reads` gains `parts`.
**R2 `batch` setting is a mapping in both modes** (rule 16: bare `25` / `all` removed):
| Value | Meaning | Allowed in |
|---|---|---|
| `{volleys: N}` / `{volleys: all}` | N consecutive volleys per call (part mode: all their parts) | volley, part |
| `{parts: N}` | N consecutive parts per call (`{parts: 1}` = one call per part) | part |
Exactly one key, positive int (`all` only under `volleys`), else `ConfigError`. `miti` becomes `{volleys: 25}`, `oneshot-split` `{volleys: all}` (YAML only; request hashes unchanged). `miti-parts` default `{volleys: 25}`. Batches may cut a volley (`{parts: N}`), so `apply_codes` must extend, not overwrite, per-volley lists (`by_volley.update` today).
**R3 Prompt render (part mode).** Same `{context, turns}` JSON. Clinician turns holding batch parts render as `parts: [{id?, text}]` in conversation order; a part of that turn outside the batch has text but no `id` (read-only); other turns stay `{speaker, text}`. Context turns before the first batch turn as today (`context_turns: 6`). Prefix = `code.md` + `segment-parts.md` add-on (05b R6) + new few-shot `protocols/miti-4.2.1/fewshot/code-parts.json` (synthetic, converted from `code.json` into id form; pipeline sets `fewshot: fewshot/code-parts.json`). 05c finalises `segment-parts.md` wording: no quotes, one entry per listed id, `code: null` when no code, ids without `id` are context.
**R4 Reply + validation.** `make_part_response_model(codes)` -> `{parts: [{id: str, code: <count id>|null}]}` (static schema, so the cached prefix is stable; ids are not enum-ed). Decoder: returned ids must equal the batch ids as a multiset; missing, unknown or duplicate => `LLMBadOutput` (existing path: halve the batch, retry each half once; single part: retry once; then `StepFailed`). The same-text rule of the volley decoder does not apply: ids are exact, nothing is "dropped", so `max_drop_rate` is rejected in part mode (`ConfigError`) and required in volley mode. A failed batch fails the run, hence the session/cell, after LiteLLM transport retries: owner rule. [verified: brainstorm PR group 5 "Failure"; `_Pass.batch`/`_once`]
**R5 Instances.** Each part -> `Instance(turn_id=part.turn_id, start/end/quote from Part, volley_id=part.volley_id, code, counted=code is not None, uncounted_reason=UNCODED if null, rationale="")`. Order = transcript order. Everything downstream is unchanged and shared: `split_on_reflection` (offsets-based, so the last coded part of a turn is the "final reflection"), `rules.apply` (per-volley once-per-code, CR beats SR, one persuasion slot), `score.count`, `aggregate.runs`, `llm.tips`, `report.build`. `coverage` stays informational.
**R6 Pipeline** `evaluations/miti-parts/pipeline.yaml`: copy of `miti` (same checks, same globals/tips/report via `../miti/...` like `oneshot-split`) with `segment.parts` after `segment.volleys` and `llm.code_batches {prompt: ../miti/prompts/code.md, fewshot: fewshot/code-parts.json, batch: {volleys: 25}, context_turns: 6}`. `combos.yaml` row `parts + llm.code_batches`: `planned` -> `active`; the 05b "planned" test is replaced by an "allowed" test. `model_kind` stays `any` (05d sets `chat`).
**R7 Engine release.** Version = the next engine version at merge time (engine-v(N+1), pyproject `0.(N+1).0`; rebase if another engine PR lands first); CHANGELOG `[Engine]`: part mode in `llm.code_batches`, `batch` mapping, `miti-parts` evaluation; `[Protocol]`: `code-parts.json` few-shot + part add-on wording. `miti` output/hashes unchanged (goldens pass untouched).
**R8 Eval PR (after engine merge).** `constants.py`: `EVALUATION_IDS += "miti-parts"`; new `LINE_EVALUATIONS = (DEFAULT_EVALUATION, "miti-parts")`; `no_line_output` tests `engine not in LINE_EVALUATIONS` (05a R6 handoff). `reports/miti.yaml` `evaluations:` += `miti-parts` (02's boot check requires every id claimed). Bump both pins (`onolys-engine`, `onolys-api`, same SHA, comment in `pyproject.toml`) + `uv lock`. Backend `/options`, `eval_cells` Literal, `create_run` and web launch form read `EVALUATION_IDS`, so no further code. [verified: grep `EVALUATION_IDS` → `catalog.py:115`, `eval_cells.py:36`, `runs/create.py:56`; web has no id list outside tests]
**R9 Line view.** Unchanged: it is per turn; a turn's code set is the union over its parts' instances; popup lists each instance with its part text as the quote. Empty rationale shows no reason (SP04's inline reasons must render an empty reason as nothing: cross-SP assumption).

## Architecture
```
miti-parts: prepare/checks -> segment.volleys -> segment.parts
  repeat n_runs: parallel[ llm.code_batches (part mode) | llm.rate_globals ]
     -> split_on_reflection -> globals.cap -> rules.apply -> score.count -> formulas
  -> aggregate.runs -> llm.tips -> report.build
part mode: Part[] -> batches ({volleys:N}|{parts:N}) -> render ids -> {parts:[{id,code}]}
           -> ids == batch ids ? Instance per part : halve/retry -> StepFailed
eval: EVALUATION_IDS + LINE_EVALUATIONS; parse_report unchanged (instances carry turn_id)
```
Product never loads it: api resolves only `MITI_EVALUATION="miti"` `[verified: api/src/onolys_api/pipeline/engine.py:60]`; `Engine.evaluations()` is used only in tests. The folder ships in the wheel but is unreachable from api routes.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Step | Extend `llm.code_batches` | New `llm.code_parts` | Rule 17/no duplication: batching, warm-up, cache, retry, halving identical |
| 2 | Mode source | Derived from segmentation via combo | `unit:` YAML key | One source of truth; a key could contradict the table |
| 3 | Batch | Mapping `{volleys:N}` / `{parts:N}`, bare forms removed | Keep int/`all` plus mapping | Rule 16; brainstorm wording |
| 4 | Ids vs drop rate | Exact id check; no `max_drop_rate` in part mode | Tolerate missing ids up to a rate | Owner: failed part fails session; nothing to locate |
| 5 | Reply | `{id, code}` only | + `rationale` | Locked brainstorm shape; cheaper (see O1) |
| 6 | Few-shot | New `code-parts.json` | Reuse `code.json` | Quote-shaped examples contradict the id schema |
| 7 | Rules/merge | Reuse `split_on_reflection`/`rules.apply` as-is | Re-merge in eval | Rule 17; identical MITI maths as `miti` |
| 8 | Line gate | `LINE_EVALUATIONS` tuple | `!= oneshot-*` check | Explicit allow-list; 05d decides its own membership |
| 9 | `batch` override per run | None; edit YAML + version | Run field | Brainstorm calls it a pipeline setting; avoids a new run key and dedupe field |

## Risks / Open Questions
- [OPEN] O1: part replies carry no rationale, so Deep dive reasons and the tips prompt (`llm_tips.py:138` passes `rationale`) have less to cite. Default: ship per the locked `{id, code}` shape; if tips quality suffers, add optional `reason` in a later engine version.
- [OPEN] O2: `{parts: 1}` is never exercised by a shipped evaluation; comparing it needs a YAML edit and a version bump. Default: covered by unit tests only; owner edits the YAML when wanted.
- [OPEN] O3: part order vs `context_turns` when `{parts: 1}`: context counts turns, so a long turn's earlier parts are read-only text, not extra context. Default: accept.
- [RESOLVED: no-op] Persuade double-counting across parts: `rules.apply` already enforces one persuasion slot per volley.
- [RESOLVED: n/a] Product exposure: see Architecture.
- [DEFERRED] Recorded live goldens for `miti-parts` (tests use scripted `FixtureClient` replies).
- [DEFERRED] Engine tag `engine-v(N+1)` after merge (agent, per 01).

## Acceptance Criteria
Engine (`engine/tests/...`):
- `batch` parsing: `{volleys: 25}`, `{volleys: all}`, `{parts: 1}` ok in part mode; `{parts: 1}` and bare `25` rejected in volley mode; two keys, `0`, `{parts: all}` raise `ConfigError`; `max_drop_rate` rejected in part mode, required in volley mode.
- Render: part batch shows ids only on batch parts; a batch cutting a turn shows its other parts without ids; context turns precede.
- Decoder: exact ids -> one Instance per part with correct `turn_id/start/end/volley_id`, null code -> uncounted; missing, unknown and duplicate id each -> `LLMBadOutput`; scripted bad reply then good halves/retries; persistent bad id -> `StepFailed`; `{parts: 2}` splitting a volley merges both batches' instances under that volley (extend test).
- Pipeline test with `FixtureClient(replies=fn)`: `miti-parts` loads (row active), runs end to end, counts obey once-per-code / CR-beats-SR / one persuasion slot across parts of one volley; report validates against `report.schema.json` with empty rationales.
- `miti`, `oneshot-single`, `oneshot-split` golden and equivalence tests pass unchanged; CHANGELOG test passes with the newest entry engine-v(N+1) == pyproject `0.(N+1).0`.
Eval:
- `EVALUATION_IDS` contains `miti-parts`; `no_line_output` false for `miti-parts`, true for `oneshot-*`; slot and line metrics return numbers for a `miti-parts` fixture combo; boot report-claim check passes; pins and `uv.lock` point at one SHA containing the engine PR.
- Launch form lists `miti-parts`; a run of it on one staged session completes (owner-visible click-through after deploy).
