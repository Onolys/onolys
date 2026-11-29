---
status: approved
summary: Index for the 11 post-revamp follow-up sub-projects (PRDs 00-06b): scope table, 6 build waves (max 2 parallel), dependency graph, locked decisions, cross-PRD seams, parallel streams (what each PRD waits on), consolidated open questions (all resolved, design approved 2026-11-29), link to owner-actions.md.
date: 2026-11-29
---
# Post-revamp follow-ups: index

Owner-only steps live in [owner-actions.md](owner-actions.md). Agents do everything else themselves.

## Rules for every PRD (builders)

- No legacy or backward compatibility: no one uses the services yet. No migrations, aliases, dual-read/dual-write, shims, old-name fallbacks, or compat-only phased rollouts; hard-cut, delete old data/names, redeploy (coding rule 16). Each PRD repeats this under "Instructions for builders".
- Agents run every step they can (code, tests, Terraform plan/apply, `gh` variables/secrets, deploys, cloud cleanup). Only [owner-actions.md](owner-actions.md) rows are for the owner.
- Follow `docs/rules/*.md`. File-length guideline changes from ~300 to ~500 lines (owner, 2026-11-29; edit lands in SP00 R8 for onolys and a tiny eval docs PR, so it is in force from W1); guidance only, no CI gate.

Source of locked decisions: [brainstorm.md](brainstorm.md). Repos: `onolys` = Onolys/onolys (product + engine), `eval` = Onolys/onolys-eval.

## Sub-projects

| # | PRD | Repo | Scope | Depends on | Wave |
|---|---|---|---|---|---|
| 00 | [00-readiness](00-readiness/PRD.md) | onolys | Green main (web-e2e flake), Terraform plan/apply staging then prod, deploy main to prod, record hosted gates, fix stale status text, file-length guideline 300 -> 500 (onolys + eval copy) | none | W1 |
| 01 | [01-report-engine-cuts](01-report-engine-cuts/PRD.md) | onolys (+ tiny eval docs commit) | Report Method -> Notes, drop citation/not-official/reflection warning (web + engine; `docs/mission.md` edited to match), Delete red, drop "close this tab"; engine-v2 + in-package CHANGELOG + `engine_version()`/`changelog()`; `core-rules.md` in both repos | 00 | W2 |
| 02 | [02-eval-ui-cleanup](02-eval-ui-cleanup/PRD.md) | eval | One nested `reports/miti.yaml`; cut Counts/Head-to-head/±1/dot plots; `globals_exact`; shared `ComboValueTable`; one combo picker everywhere; legend from engine protocol; line view "All" | none | W1 |
| 03 | [03-per-combo-runs](03-per-combo-runs/PRD.md) | eval | One run doc = one engine x combo; no launch doc; runs page multi-select (<=4), Open/Re-run/Cancel/Delete; duplicate guard; multi-run compare `?runs=`; `engine_identity()` seam; purge old data at deploy | 02 | W2 |
| 04 | [04-version-global-perline](04-version-global-perline/PRD.md) | eval | `engine-vN` + sha per run, changelog dialog + route, Global view tab, per-session line table, inline line reasons, pin bump to onolys main | 01, 03 (also 02) | W3 |
| 05a | [05a-per-slot-metric](05a-per-slot-metric/PRD.md) | eval | `slot_accuracy`/`slot_macro_f1`/`slot_detail` on fixed volleys, engine merge rules; Deep dive "Slot-level agreement" | 02, 03 (route/fixture changes), 05b (public engine exports) | W4 |
| 05b | [05b-parts-splitter](05b-parts-splitter/PRD.md) | onolys (engine) | `segment.parts` step (pysbd + thin pass), `combos.yaml` table (volley rows only) + pipeline load check, public exports `build_volleys`/`merge_codes`/`segment_params`; `miti` unchanged | 01 | W3 |
| 05c | [05c-miti-parts](05c-miti-parts/PRD.md) | onolys (engine) then eval | `miti-parts` evaluation: part mode in `llm.code_batches`, `batch` mapping, `{id, code}` reply; eval registers id, `LINE_EVALUATIONS`, pin bump | 05a, 05b (also 01, 02, 03) | W5 |
| 05d | [05d-miti-jev](05d-miti-jev/PRD.md) | onolys (engine) then eval | `miti-jev` evaluation via LiteLLM `adecisions` (TypeSafe Jev): `decide` seam, `kind` + model-kind column in combos, `code.jev`, `jev.rate_globals`, report `classifier` block, kind check on launch (UI blocks mixed kinds) | 05c (also 05a, 05b, 04, 01); eval PR after 05c eval PR after 06b | W6 |
| 06a | [06a-onolys-cleanup](06a-onolys-cleanup/PRD.md) | onolys | architecture.md rewrite + ADRs folded, drop eval docs, voice 7 -> 3 modules (<= 500 lines each; owner-approved), admin host/site retirement (agent), resolver SA off `DEPLOYER_STAGING_SA`, WIF var names, `live-tfvars.py`, `EVAL_CAP_DAY` -> `SESSION_CAP_DAY`, prod Resend SMTP, `BlobStore.read_range`, export `MAX_CHANGE_GOAL_CHARS` | 01, 00 | W4 |
| 06b | [06b-eval-cleanup](06b-eval-cleanup/PRD.md) | eval | Eval docs refresh + new `backend-api.md`, drop `EVAL_` prefix (settings + GitHub vars), `git_sha` out of tfvars, seed tests via real create_run/tick/worker, import onolys constant + `read_range` | 06a, 04, 03 | W5 |

## Build waves (max 2 in parallel)

| Wave | Pair | Needs |
|---|---|---|
| W1 | 00 readiness (onolys) ‖ 02 eval UI cleanup (eval) | none |
| W2 | 01 report+engine cuts (needs 00) ‖ 03 per-combo runs (needs 02) | W1 |
| W3 | 05b parts splitter (needs 01) ‖ 04 version/Global view/per-line (needs 01, 03) | W2 |
| W4 | 06a onolys cleanup (needs 01) ‖ 05a per-slot metric (needs 02, 03, and 05b merged for the public engine exports; 05b is in W3, so the order holds) | W3 |
| W5 | 06b eval cleanup (needs 06a, 04) ‖ 05c miti-parts (needs 05a, 05b); merge order: 06b merges before 05c's eval PR | W4 |
| W6 | 05d miti-jev (needs 05c) | W5 |

Notes:
- Each wave's pair sits in different repos/areas so they do not conflict, with the exceptions flagged under "Seams" (W5 both touch eval). W5 merge order (owner, 2026-11-29): 06b merges before 05c's eval PR; the 05c engine PR (onolys) is independent and may merge any time after 05b.
- Merge order in eval: 06b -> 05c eval PR -> 05d eval PR (all touch the pin, `constants.py`, `uv.lock`).
- Engine version bumps: 05b, 06a, 05c, 05d each bump the engine version (01 is engine-v2 / `0.2.0`; later PRs use "the next engine version at merge time", engine-v(N+1) / `0.(N+1).0`). The PR that merges later rebases and takes the next N (CHANGELOG + pyproject minor).
- Eval pin bumps (`onolys-engine` + `onolys-api` `rev` in `pyproject.toml` + `uv lock`, both to onolys main at coding time): 04 (after 01), 05c, 05d, 06b.

## Dependency graph

Edges are every "Depends on" in the PRDs (A --> B = B needs A). Extras beyond the wave list are in the table above and marked dotted.

```mermaid
graph LR
  00 --> 01
  00 --> 06a
  01 --> 04
  01 --> 05b
  01 --> 06a
  01 -.-> 05c
  01 -.-> 05d
  02 --> 03
  02 --> 04
  02 --> 05a
  02 -.-> 05c
  03 --> 04
  03 --> 05a
  03 --> 06b
  03 -.-> 05c
  04 --> 06b
  04 -.-> 05d
  05b --> 05a
  05a --> 05c
  05a -.-> 05d
  05b --> 05c
  05b -.-> 05d
  05c --> 05d
  06a --> 06b
```

Cross-SP interface edges (declared in PRDs, not "Depends on" lines):
- 05b -> 05a: 05b exports `build_volleys`, `merge_codes` (MITI merge rules: once per code, CR beats SR, one persuasion slot) and `segment_params` from `onolys_engine`; 05a imports only those (no private `steps.*` imports) and is blocked on them at its R7/snapshots; also blocked on 03 for route/fixture changes.
- 04 reads the 03 seam: `runs/versions.py:engine_identity()` (03 stub body, 04 fills), `?runs=` compare loader, run doc fields.
- 04 reads 01: `engine_version()` / `changelog()`.
- 05a/05c/05d: every counted instance must keep `turn_id` (05a R6); 05c extends the line gate to `LINE_EVALUATIONS`, 05d appends itself.
- 02 -> 05c/05d: `reports/miti.yaml` `evaluations:` list gets `miti-parts`, `miti-jev` (boot check requires every id claimed).
- 05b -> 05c/05d: 05b ships volley rows only (a check, not a source); pipelines name their add-on (`with.addon`, key added by 05b); 05c appends `parts + llm.code_batches | segment-parts.md` and its pipeline names `addon: segment-parts.md`, 05d appends `parts + code.jev` and adds the model-kind column, `Combo.check_kind` and its wiring. No `planned`/`status` rows.
- 06a -> 06b: `BlobStore.read_range`, `onolys_engine.MAX_CHANGE_GOAL_CHARS`.
- 01 -> 06a/05b/05c/05d: CHANGELOG format, parser test, "bump on engine/protocol change" rule.

## Locked decisions (see brainstorm.md for the full list)

- Engine versioning: integer N, tag `engine-vN`, pyproject `0.N.0`, in-package `CHANGELOG.md` (`## engine-vN — date`, `[Engine]`/`[Protocol]` lines), `engine_version()` + `changelog()` public accessors; any engine/protocol change bumps in the same PR (core-rules).
- Item/dataset change = new id (core-rules rule 2).
- One run per combo (engine x model/settings), `launch_id` tag only, no launch doc; comparable = equal `session_set_hash`; compare key = `run_id`; max 4 runs; exact-duplicate guard (`dedupe_key`).
- Reports: one `reports/miti.yaml` per evaluation family with an `evaluations:` list; tabs come from the API; shared combos picker.
- `combos.yaml` lists the allowed (segment, coder, add-on, model-kind) combinations and is only a mandatory check at pipeline load; each `pipeline.yaml` names its segment step, coder step and add-on (`with: {addon: <file>}` on the coder step); `kind: chat|classifier` in models.yaml (05d).
- Report text (owner, 2026-11-29): not-official notice + Moyers citation live on landing page/terms; `docs/mission.md` updated by 01; `reflection_before_client_speech` warning dropped (exception noted under mission principle 3).
- Coding rule 5 allowed exception: eval-only optional report fields (the `classifier` block), null in the product (05d edits rule 5 in both repos).
- Eval owns eval docs (06a deletes onolys copies, 06b rewrites eval's).
- Resend for prod auth mail (06a), custom SMTP sender in Identity Platform.
- No legacy/backward compatibility anywhere (nobody uses the services yet; coding rule 16): hard cuts, no aliases/shims/dual names, delete old data.
- File-length guideline 500 lines (SP00 R8).
- No migration (rule 16): purge old eval data (`eval_runs`, `eval_cells`, `eval_slots`, `eval-reports/` blobs) at SP03 deploy, and again at SP04 deploy if not deployed back to back.
- Failure rule: a failed part/batch fails the session/cell; re-run whole run.
- No new prod-visible scope: MITI-only product; `miti-parts`/`miti-jev` are eval-only.

## Seams and conflicts between PRDs

1. Lane cap: [RESOLVED (owner): `MAX_LANES` = 4] 02 sets it to 4 (not 3) and the default top selection accordingly; 03 allows 4 runs; 04 Global view has no cap.
2. 02 default: all combos, capped at 4 (`MAX_LANES` = 4), also for Overview/More analysis; 03 changes picker keys to run ids and the default to "all selected runs" (<= 4). 03 supersedes 02's default.
3. 02 adds `GET /compare/lines` and `GET /reports` keyed by a single run; 03 renames all to `/v1/compare/*?runs=` (no aliases). 02 tests, fixtures (`report-*.json`) and snapshots get regenerated again by 03.
4. 02 picks the report file from `combo.engine` per run; 03 makes engine per-run; 05c/05d add ids to `evaluations:` in the same file.
5. 03's `engine_identity()` body (package version + `direct_url.json` sha) is replaced by 04 (`engine_version()` int). Both carry the same `vcs_info` risk (03 O2 / 04 O1); 03 has an `ENGINE_GIT_SHA` fallback, 04 does not (smoke assertion instead). Align at 04 coding.
6. 03 renames `engine_git_sha` -> `eval_git_sha` and `engine_versions` -> `protocol_version`; 04 stores `engine_version` as int where 03 stored the package version string. Resolution: 03 and 04 deploy together to prod-eval (one purge), OR 03 stores the engine version as an int from day one (agent B makes 03 store the int; see 03 PRD). Either way no string-version runs survive.
7. SP04 defines `EVALUATIONS_WITHOUT_REASONS = (miti-parts, miti-jev)` up front (one rule: quote-only line, no reason text); 05c and 05d only add tests for that display, neither appends to the constant.
8. 05d adds `classifier` block to the PRODUCT report schema and `report.d.ts` (eval-only field in a product contract); requires fixture regen (`"classifier": null`) of the 01 fixture list and `check:api`.
9. 05d adds the model-kind column (`chat` on existing rows) and `check_kind`; 05b has no `planned`/`any` scaffolding; 05d's load rule (classifier pipeline has no `llm.*`) interacts with 05b "exactly one coder" rule (`jev.rate_globals` named to avoid a second `code.*`).
10. 05c changes `batch` syntax (bare `25`/`all` removed) in `miti` and `oneshot-split` pipelines (YAML only, request hashes must not move); volley wording stays in `code.md` and no add-on is named for volley pipelines, so goldens do not move.
11. 05a metric uses pre-split volleys (not engine's final split volleys): slot scores differ slightly from a coder's own counts (05a O3). 05a is placed before 05c/05d so they can compare on slots.
12. W5 pair is not repo-disjoint: 05c's eval PR and 06b both edit eval `pyproject.toml` + `uv.lock` (pin), `constants.py` (EVALUATION_IDS vs removed `MAX_CHANGE_GOAL_CHARS`) and backend tests. [RESOLVED (owner): 06b merges before 05c's eval PR]; 05c rebases onto it.
13. 06b docs (eval-site, backend-api, route-coverage test) are written in W5, before `miti-parts`/`miti-jev` ship (W5/W6): 05c/05d eval PRs must update the eval docs/route table (06b adds a test asserting every route appears in `backend-api.md`).
14. 06b seeds tests through SP03's `create_run`/tick/worker shape, so it must come after 03 and after any run-model churn (04 adds fields; 05d adds kind check in `create_run`).
15. Engine CHANGELOG + pyproject minor are touched by 05b, 06a, 05c, 05d: guaranteed textual merge conflicts; rebase takes the next N. Root `uv.lock` (`onolys-engine` member version) is a guaranteed conflict file for every engine bump, and eval `uv.lock` for every eval pin bump (04, 05c, 05d, 06b): relock after each rebase (core-rules rule 1). 06a's `MAX_CHANGE_GOAL_CHARS` entry is the only one with no behaviour change.
16. 06a and 00 both apply Terraform to staging + prod (00 first); 06a removal of `deployer_staging` must follow the resolver cutover (06a R4 ordering). 06a `SESSION_CAP_DAY` rename and 06b `EVAL_*` rename touch different repos but deploy independently.
17. 01 puts a copy of `core-rules.md` in eval (tiny docs commit to eval main) while 02 runs in parallel in W2/W1; 06b only verifies it. 04 pin bump is the first time eval consumes 01's changelog.
18. 05d changes `NewRun.tsx`, `catalog.py`, `runs/create.py` (SP03-owned) and `GlobalView`/`LaneTable` (SP04-owned) for the kind check and no-reason branch: modifications of earlier SPs' files, fine by order.

## Open questions (consolidated)

All 36 resolved 2026-11-29; each PRD marks its items `[RESOLVED: ...]`. Owner answers:

| Item | Answer |
|---|---|
| SP02 O1 | Keep `count_error` sort; `globals_exact` replaces the +-1 column |
| SP03 O1 | Line-view `MAX_LANES` = 4 (SP02 says 4 too) |
| SP05c O1 | No rationale needed: tips/reasons cite the part's own text as the quote |
| SP05d O3 | Accept the `classifier` block in the product report schema |
| SP06a O1 | 3 voice modules `provider.py`, `service.py`, `relay.py`, each <= 500 lines; guideline raised ~300 -> 500 lines (SP00 R8) |
| SP01 mission | Not-official line, Moyers citation and `reflection_before_client_speech` warning dropped from the report; live on landing page/terms; SP01 edits `docs/mission.md` |
| SP05b/c/d combos | Combos table = mandatory check only; pipeline YAML names the add-on (no coding-rule amendment) |
| SP05d rule 5 | Keep Jev `classifier` block in product report schema; one-line rule 5 exception (05d) |
| W5 order | 06b merges before 05c's eval PR |

Every other item took the PRD's stated default (see each PRD's Risks / Open Questions). No owner decisions pending. Real owner-only actions are in [owner-actions.md](owner-actions.md).

## Owner-only manual steps

See [owner-actions.md](owner-actions.md): OA1 Resend account (+ domain verify only if the agent lacks DNS access), OA2 Resend key, OA3 TypeSafe key, OA4 approve `production` deploy-prod runs; OA5-OA8 only if the agent's own attempt fails. OA9 (inbox check) is agent work. Everything else (Terraform apply, `gh variable` moves, data purges, admin retirement, Claude docs, screenshot review, staging click-throughs) is agent work.

## Parallel streams

Each PRD can be picked by a separate dev/agent stream (cap 2 concurrent on this machine, but nothing technical stops more). A stream builds everything independent first and waits only at the listed point. Full tables are in each PRD's "Blocked on" section; eval PRDs are summarised from their Depends-on lines and the seams above.

| PRD | Waits on | Can start before it | Blocks at |
|---|---|---|---|
| 00 | nothing (OA4 click, OA5 if ADC fails); also lands the 500-line rule (R8) | everything | prod deploy approval |
| 01 | 00 green main | all code (web, engine cuts, CHANGELOG, core-rules) | PR merge (green CI), prod deploy |
| 02 | nothing | everything | - |
| 03 | 02 (shared `combos` param, ComboSelector, route signature) | run model, `create_run`, scheduler, purge script | web compare/picker + `reports_routes` signature |
| 04 | 01 merged (engine_version/changelog, pin), 03 (run docs, `engine_identity()` seam, `?runs=`), 02 | changelog dialog, `line_table.py` metrics, Global view layout against fixtures | pin bump, run-doc fields, `?runs=` loader |
| 05a | 02 (nested `reports/miti.yaml`, `ComboValueTable`), 03 (route/fixture changes), 05b merged (public `build_volleys`, `merge_codes`, `segment_params`) | `metrics/slots.py` against hand-built volleys | R7/snapshots (03, 05b), yaml section + leaderboard columns |
| 05b | 01 merged (CHANGELOG, parser, `engine_version()`) | splitter, combos table, load check, add-ons, `check_kind` | version bump + CHANGELOG entry, PR merge |
| 05c | 05b merged (`Part`, combos, add-on); 05a, 02, 03 (eval PR); 06b merged before the eval PR | batch mapping, reply model + decoder, render, instance builder with hand-built `Part`s | combos row flip (05b), eval PR (needs engine merge, 05a, 03, 06b) |
| 05d | 05c merged (part-instance builder, `LINE_EVALUATIONS`); 05b; 05a/04 (eval views); OA3 key; eval PR after 05c eval PR after 06b | LiteLLM bump, `kind` + `max_concurrency`, `decide` seam, protocol `levels`, prices, kind check | `code.jev` (builder), combos flip + pipeline, eval wiring, staging run (key) |
| 06a | 00 (applied infra, prod = main), 01 (engine entry) | docs, voice merge (3 modules), `SESSION_CAP_DAY`, `read_range`, `live-tfvars.py` | infra applies (00), R10 CHANGELOG (01), R8 (OA1, OA2) |
| 06b | 06a merged (`read_range`, `MAX_CHANGE_GOAL_CHARS`), 04, 03 | `EVAL_` rename code + infra plan, `live-tfvars.py` copy, seeding rewrite against 03's shape | pin bump, docs final (describe 03/04 state) |

Rules for parallel streams: rebase on the latest main before merge; engine PRs (05b, 06a, 05c, 05d) each take the next engine version at merge time (CHANGELOG + pyproject conflicts expected, last merger rebases); eval PRs touching `pyproject.toml`/`uv.lock` pin rebase on each other (06b first, then 05c eval, then 05d eval). 05a needs 05b merged for its engine imports.
