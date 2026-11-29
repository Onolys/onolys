---
status: draft
summary: Per-combo run storage in onolys-eval — one run doc = one evaluation type x model/settings x dataset x session-id set; no launch doc; runs page with multi-select (up to 4 comparable), per-run Open/Re-run/Cancel/Delete, exact-duplicate guard, multi-run compare loader, old data purged at deploy.
date: 2026-11-29
---
# PRD: 03 Per-combo runs, runs page, re-run guard

Repo/branch: Onolys/onolys-eval (`feat/per-combo-runs`, off main after SP02) · Depends on: 02 (shared `combos` param, one ComboSelector) · Owns: `backend/.../{eval_group.py,eval_cells.py,eval_view.py,eval_delete.py,read_runs.py,matrix.py,catalog.py}`, `runs/*`, `scheduler/*`, `compare/*`, `reports_routes.py` (route signature only), `repository/firestore.py`, `web/src/{Runs,NewRun,api,CancelRunDialog,RunConfigDialog}.tsx`, `web/src/run/*`, `web/src/compare/{compareUrl,compareApi,CompareLink}.ts*`. Does not own: engine-version semantics/changelog (SP04), report YAML/tab content (SP02).

## TL;DR
Today one click = one `eval_runs/{id}` doc holding many engines x combos, and compare is keyed by that id. Make the run doc itself the unit: exactly one engine x combo, its own sessions, status, cost. A launch just creates N independent run docs (tagged `launch_id`, no launch doc). The runs page lists runs, lets you tick up to 4 with the same session-id set, and opens them in one compare. Launch refuses exact duplicates unless confirmed. Old runs are deleted at deploy, no migration.

## Problem
| Gap | Evidence |
|---|---|
| Run doc embeds `engines[]`, `combos[]`, `saved_config.resolved_combos{}`, Human units | [verified: `eval_group.py:build_group_doc`; `scheduler/plan.py:plan_cells` loops engines x combos x repeats] |
| Compare/report keyed by one `eval_run_id`; combo key `engine\|model/tier/effort` is unique only within a launch | [verified: `compare/source.py:eval_run`; `reports_routes.py` prefix `/v1/eval-runs/{eval_run_id}`] |
| `engine_versions` = MITI protocol version, `engine_git_sha` = eval backend's own deploy sha, not the engine's | [verified: `runs/create.py:136-137`, `_git_sha()` reads `GIT_SHA`] |
| No cross-launch compare, comparability check, guard, per-combo cancel/delete | brainstorm PR 3 |

## Goals / Non-Goals
Goals: brainstorm PR 3 as locked. Non-goals: engine-version naming + changelog panel (SP04), re-run failed sessions only, dataset fingerprint, migration, launch-level history/grouping UI beyond a filter, human as a stored run.

## Requirements
**R1 Run = one combo.** `eval_runs/{run_id}` doc (collection name kept) holds one `engine` (evaluation id), one `combo`, one `route_snapshot`, `repeats`, pinned `sessions{sid: entry}` (existing entry shape), `status`, counters, `usage`, `cost_usd_est`. Cells keep `eval_run_id`; tick, lease, slot and cell-worker logic is unchanged except the touch points in Architecture. Per-run limit: `sessions x repeats <= MAX_UNITS`; a launch is also capped at MAX_UNITS total units (today's rule, via `plan_units` before any write).
**R2 Launch.** `POST /v1/runs` keeps its body minus `human` (engines x selection x repeats x input). Server expands engines x combos -> N run docs sharing `launch_id`, `name`, `description`, `created_by`. Response `{launch_id, runs:[{run_id, engine, combo_key, status}]}`. Human is never a run: reference = session gold read at compare time (`has_human`, already derived from gold).
**R3 Run fields** (new/renamed): `launch_id`, `engine`, `combo{model,tier,effort}`, `combo_key`, `route_snapshot`, `session_set_hash`, `session_count`, `dedupe_key`, `engine_version`, `engine_git_sha`, `eval_git_sha` (rename of today's `engine_git_sha`), `protocol_version` (rename of `engine_versions`), `coded_span`, `change_goal`, `language`. Removed: `engines`, `selection`, `combos`, `saved_config`, `base_preset`, `human`. Cost/usage per run = existing `usage`, `cost_usd_est`, `unpriced_units`.
**R4 Version seam (SP04 owns meaning).** One function `runs/versions.py:engine_identity() -> {engine_version, engine_git_sha}` called at run creation only. SP03 body: `engine_version` = installed `onolys-engine` package version; `engine_git_sha` = `vcs_info.commit_id` from the installed dist's `direct_url.json`. SP04 may change the body (e.g. `engine-vN` from the changelog) without touching anything else. Re-run calls it again (current engine).
**R5 Cancel / Delete per run.** Cancel = existing flag path (`cancel_run` -> tick `cancel_cells`): keeps finished cells, cancels queued, in-flight finish; end status `cancelled` (0 done) or `partial`. Delete = existing `deleting` + Cloud Tasks path, only when status in terminal states (`done|partial|failed|cancelled`), permanent.
**R6 Re-run.** `POST /v1/runs/{id}/rerun` (no editable body except optional `name`): one new run doc, same input, pinned sessions (transcript sha re-verified, else 409), same saved `route_snapshot`, current `engine_identity()`, new `launch_id`; no guard; old row kept. NewRun's "rerun prefill" mode is deleted (rule 16).
**R7 Duplicate guard.** `dedupe_key = sha256(canonical{input dataset_id|upload_id, session_set_hash, engine, engine_version, route_snapshot.alias, repeats, coded_span, change_goal, language})`. `route_snapshot.alias` already hashes the full resolved route (litellm id, effort/extra params, all defaults filled) [verified: `eval_cells.py:RouteSnapshot.alias`]. Matches = runs with equal key and status in `done|queued|running`. If any launch item matches and `allow_duplicates` is not true: `409 {code:"duplicate_runs", matches:[{run_id, combo_key, engine, status, created_at, engine_version}]}`, nothing created. Web: popup listing each match with a new-tab link (Open for finished, run detail for running); buttons "Run all anyway" (resend with `allow_duplicates:true`) / "Cancel".
**R8 Runs page** (`Runs.tsx` History). Columns: select, date, dataset, sessions (count), evaluation type, model/tier, settings (effort, repeats), engine version, status, failures (`failed_units`), cost, actions. Existing search/filter/sort kept on the new columns. `?launch=<id>` filter (server `where launch_id ==`). Selectable iff status in `done|partial|cancelled` and `done_units > 0`. After the first tick, rows with a different `session_set_hash` grey out (unselectable, tooltip "different sessions"); at 4 the rest disable. Soft differences (status, failures, settings, repeats, version) never block. "Compare (n)" opens compare. Row actions: Open (compare of that one run), Re-run, Cancel (active only), Delete (terminal only), Details (existing run detail: header, usage tiles, unit table).
**R9 Multi-run compare.** Compare takes `runs=id1,..,id4` (1-4); routes `GET /v1/compare/{reports|reports/{id}|line-matches|lines|turn|reasoning}` replace `/v1/eval-runs/{id}/...` (no aliases). Within compare the combo key = `run_id`; `combos` (SP02's shared param) = subset of those keys, default all selected runs. Combo payload adds `label` (model/tier/effort; engine version appended when labels collide), `engine`, `engine_version`, `status`, `failed_units`. Human stays the fixed reference. Different `session_set_hash` -> `422 runs_not_comparable`; any run active -> `409 not_finished`; sessions with no result for a run show n/a (existing missing-cell path).

## Architecture
```
POST /v1/runs -> resolve sessions (ensure_session) -> expand engine x combo -> per item:
   build_run_doc(...) + dedupe_key -> guard check (query dedupe_key ==) -> create docs -> enqueue tick per run
tick/cells/slots: unchanged machinery, doc has 1 engine + 1 combo (plan_cells = repeats only)
GET /v1/compare/*?runs=a,b[&combos=] -> CompareLoader.load(run_ids)
     = per run: eval_run(run) + cells, combo_key := run_id, merged into ONE projection
       {group{status=any-active?running:done, sessions (equal sets), combos[1 per run]}, cells[]}
     -> load_compare_data / metrics / reports unchanged (keys are already opaque strings)
```
- Touch points for single engine/combo: `scheduler/plan.py:plan_cells,provider_of`, `scheduler/state.py:rollup` (drop human arithmetic), `scheduler/admission.py:_create` (route from `route_snapshot`), `eval_view.py` (drop `human_unit_id`/human unit), `eval_delete.py:_release_slots`, `matrix.py:plan_units` (drop human), `catalog.py` (drop human EngineOption/default), `compare/source.py`, `read_runs.py` SUMMARY_FIELDS (+ `session_set_hash,session_count,launch_id,failed_units,engine_version,eval_git_sha`).
- Cache: `compare/cache.py` key = (sorted run-id tuple, stamp hash); entry terminal only when every run is terminal.
- Firestore: only equality or existing orderings (`created_at, __name__`, `status in` + `__name__`), so no new composite index; `dedupe_key` and `launch_id` get automatic single-field indexes [verified: no composite index resource in `infra/`; only a TTL field].
- Web: `CompareUrlState.run` -> `runs: string[]` for `view=compare`; `RunSummary` becomes singular (`engine`, `combo`); `compareApi` methods take `runIds[]`; `CompareLink` emits `runs`.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Launch record | None; `launch_id` tag + `?launch=` filter | Thin launch doc | Brainstorm: runs independent; a tag gives grouping with no second source of truth |
| 2 | Run doc | Reuse `eval_runs` doc, singular engine/combo | New collection; list-of-one fields | Scheduler/lease/delete code keeps working; singular fields cannot drift to multi-combo (rule 16) |
| 3 | Comparability | Equal `session_set_hash` = sha256 of sorted content-hashed `sid`s | Dataset session ids; overlap | `sid` already changes with transcript/gold/span, so an edited item is a new id automatically [verified: `eval_sessions.py:128-133`] |
| 4 | Guard key | `dedupe_key` above, server side | Client-side check; looser key | Server is authority; key mirrors the locked fields; settings = resolved route hash |
| 5 | Guard scope | `done` + `queued/running`; not partial/cancelled/failed | Any status | Builder check; partial results do not satisfy a re-launch |
| 6 | Compare combo key | `run_id` | `engine\|combo_key` + run suffix | Same combo can appear in 2 runs (versions, re-runs); id is unique, opaque, no parsing |
| 7 | Human | Not a run; gold-based reference | Keep a human "unit" | Gold is fixed data, not a cost-bearing run |
| 8 | Compare routes | `/v1/compare/*?runs=` | Keep `/eval-runs/{id}` + extra ids | One id in the path no longer fits |
| 9 | Re-run snapshot | Reuse saved route, new engine identity | Re-resolve current route | "same settings"; existing pinned-snapshot behaviour |
| 10 | Rename `engine_git_sha` | -> `eval_git_sha`; new `engine_git_sha` = engine's | Keep misnamed field | Brainstorm lists both; today's name is wrong |

## Manual steps
None owner-only. Agent cloud action at deploy (staging then prod, after merge, same maintenance window; owner not needed): (1) list `eval_runs` with `status in queued,running` and cancel/await; (2) after the new backend is live, bulk-delete Firestore collections `eval_runs`, `eval_cells`, `eval_slots` and blobs under `eval-reports/` (keep `eval_sessions`, `eval_uploads`, transcripts, gold: content-addressed, reusable); (3) verify counts = 0. Pending Cloud Tasks for purged docs no-op (tick returns `noop` on missing doc; `claim_cell` returns `missing`).

## Risks / Open Questions
- [OPEN] Line-view lane cap is 3 (SP02 R5) but compare allows 4 runs. Default: raise `MAX_LANES` to 4 in SP03 (4 + Human fits), SP02 constant is a one-line change.
- [OPEN] `direct_url.json` may lack `vcs_info` under the eval Docker build. Default: verify at coding; fall back to the pinned sha read from `uv.lock` at image build into env `ENGINE_GIT_SHA`; SP04 can supersede.
- [OPEN] Running runs in compare. Default: not selectable (data incomplete, `not_finished` gate stays); partial/cancelled are selectable.
- [RESOLVED: server check-then-create, not transactional] A double-click race can still create a duplicate; acceptable, deliberate overrides exist.
- [RESOLVED: no change] Cap of 4 enforced in UI and server (`422 too_many_runs`).
- [DEFERRED] Launch-level rollup page; "re-run failed sessions only".

## Acceptance Criteria
- Launching 2 models x 1 evaluation x 3 sessions creates 2 run docs (same `launch_id`), each with 1 combo, 3 `sessions`, own cells/cost; no human unit; total units = 2 x 3 x repeats.
- Cancelling one run leaves the other running; finished cells of the cancelled run remain and its status is `partial` or `cancelled`; Delete returns 409 while it is active and removes cells + blobs + doc when terminal.
- Re-run creates a new run with current `engine_identity()`, same `session_set_hash`, no popup; the old run remains.
- Launch of an exact duplicate (done or running match) returns 409 `duplicate_runs` with matches and creates nothing; same body with `allow_duplicates:true` creates; changing engine version, model, effort, repeats or session set yields no match; a partial/cancelled match does not trigger.
- Runs page: after ticking a run, rows with a different session set are aria-disabled; 5th pick is blocked; running rows unselectable; Compare opens `?view=compare&runs=a,b`.
- Compare of 2 runs from different launches returns metrics identical to the same two combos in one old-style run (fixture parity test); different session sets -> 422; one active -> 409.
- Same combo in two runs shows two distinct chips (labels disambiguated by engine version).
- `grep -rn "human_unit_id\|eval-runs/{eval_run_id}\|saved_config\|\"engines\"\] *\bin\b"` over backend/web returns nothing.
- Tests only for changed code: `test_read_runs*`, `test_eval_delete`, `test_matrix`, `scheduler/`, `compare/`, `runs/` backend tests; web `Runs`, `NewRun`, `CompareLink`, `compareUrl`, `RunLifecycle` tests.
