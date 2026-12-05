---
status: draft
summary: Engine keeps up to 7 tips (keep 5 to 7); new pipeline.yaml setting show 3; the product API trims tips to the first `show` at serve time, eval untouched
date: 2026-12-05
---
# PRD: Tips: keep 7, show 3 (SP01)

**Repo/branch:** onolys, `feat/clinician-detect-and-access-limits` (Phase 1)
**Depends on:** none (brief: `../brainstorm.md`, decisions #18, #26 locked).
**Owns:**
- Engine config: `onolys/engine/src/onolys_engine/config/evaluations/{miti,miti-parts,oneshot-split,oneshot-single}/pipeline.yaml`.
- Engine code: `implementation/steps/report/llm_tips.py` (both tips steps), `implementation/core/engine.py` (+ loader) for `show` exposure; docstring fixes ("first five").
- API: `onolys/api/src/onolys_api/routes/runs.py` (`get_report`), `pipeline/engine.py` (read `show`).
- Tests: `onolys/engine/tests/implementation/steps/report/test_llm_tips.py`, `onolys/api/tests/` (report route). Docs: `docs/onolys/reference/public-api.md`.
- **Shared with other sub-projects:** `pipeline/engine.py` (SP07 adds clinician detection call; trivial merge), `routes/runs.py` (SP05 removes `POST /sessions/{id}/runs`, same file, different route). Nothing else.

## TL;DR
The model proposes up to 7 tips, code keeps the first 7 valid ones (was 5). A new `show: 3` next to `keep` in `pipeline.yaml` says how many the product displays. `GET /sessions/{id}/reports/{version}` returns only the first `show` tips; the stored report and run artifacts keep all 7, so eval (which never calls that route) shows all kept tips.

## Problem
Five tips is too many to read, but the owner wants a bigger pool to rank from and later to tune the displayed count without re-running. Today `keep` is both pool size and display size.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| `keep` 5 to 7 in all 4 pipelines | Changing `MAX_TIPS_PROPOSED` (already 7) |
| `show: 3` configured in `pipeline.yaml`, one place | A web-side constant or flag for the count |
| Product serves first `show` tips on every product report path | Changing the eval site or its summary/compare output |
| Stored report keeps all kept tips (audit, eval, raising `show` later) | Refund/charge changes on tips failure (#26: none) |
| Tips failure still never blocks the report | Re-ranking or re-prompting tips |

## Requirements
1. `keep: 7` in every `pipeline.yaml` that has it, including `tips.validate` in oneshot-single [verified: `grep -rn keep config/evaluations --include=pipeline.yaml` -> 4 files: miti:24, miti-parts:27, oneshot-split:20, oneshot-single:18, all `keep: 5`].
2. `show: 3` added to the same `with:` of the same 4 entries. Valid when integer, `1 <= show <= keep`; invalid fails at pipeline load (`ConfigError`), not mid-run.
3. `GET .../reports/{version}` returns `report["tips"][:show]`. `show` comes from the loaded MITI engine, not an API constant.
4. The stored report doc, blob and `tips` artifact stay untrimmed.
5. `fewer_tips` warning semantics unchanged (it still means fewer than `MIN_TIPS=3` valid; with `show=3`, the user sees exactly the case where nothing is hidden).
6. Fix stale docstrings in `llm_tips.py` ("first five", "Valid tips (first five, ranked)").

## Evidence (current state)
| Claim | Evidence |
|---|---|
| Proposal cap is 7 | `constants.py:145 MAX_TIPS_PROPOSED = 7  # prompt: "at most 7 tips"`; `llm_tips.py` `res.parsed.tips[:MAX_TIPS_PROPOSED]` and `validate_tips` slice `state.tip_proposals[:MAX_TIPS_PROPOSED]` |
| Prompt says 7, best-first | `config/protocols/miti-4.2.1/instructions/tips_rules.md:2` "Propose up to 7 short, practical tips, most useful first" |
| Ranking is real order | `validate_proposals` assigns `rank=len(valid)+1` in proposal order, stops at `keep`; web sorts by `rank` (`ReportSections.tsx:193`). Ordering rests on the model following "most useful first" (not machine-checked) |
| Only `keep` bounds the kept count | `validate_proposals`: `if len(valid) >= keep: break`; `keep` is a step kwarg, bound at load via `inspect.signature(...).bind` (`loader.py:50`), so an unknown `with` key like `show` fails load today |
| Tips failure never blocks report | `_degraded()` sets `tips_failed`, adds `STAGE_TIPS` to `failed_stages`, returns state; `report.build` still runs and `publish_report` is called (`run.py:177-183`) |
| Product reads reports only via API | Firestore rules deny everything but `session_status` (`firestore.rules:15`); web has no Firestore report read (`grep reports onolys/web/src` -> route constant only); sole report route `runs.py:189 getReport` |
| Eval does not use the product route | eval backend runs `Engine` itself and reads its own stored cells (`eval_cells.py`, `compare/loader.py` parse `parsed.tips` from stored run output); no `getReport` use [verified: grep onolys_api in eval -> none] |
| No PDF/export | `grep -il pdf onolys/web/src onolys/api/src` -> only `Terms.tsx` (legal text) |
| Web public sample | `features/report/sample.ts` is static and bypasses the API; 1 tip, below `show` |

## Architecture
```
pipeline.yaml  llm.tips/tips.validate with: {keep: 7, show: 3}
   |-- engine step: keeps first `keep` valid tips  --> report.tips (7) + artifact (7)
   |-- Engine.tips_show (new, validated at load)   --> API
API GET /reports/{v}: report = {**d.report, "tips": d.report["tips"][:miti_engine().tips_show]}
eval backend: reads stored report/artifacts directly --> all 7
```
`show` is a `with:` key, so the step signature must accept it or load rejects it. The steps take `show: int` and document that the product reads it via `Engine.tips_show`; the engine loader validates `1 <= show <= keep` and `Engine.tips_show` returns the value from the pipeline's tips call (`calls_of(...)`, same helper `requires_change_goal` uses).

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Where to trim | Serve time, in `get_report` | Publish time (engine or API trims before `publish_report`) | Eval runs the same engine/pipeline; trimming in engine would hit eval (violates #18). Publish-time in API loses tips 4-7 permanently and blocks raising `show`. Serve time keeps stored data whole; one call site |
| 2 | Where `show` lives | `with:` of tips step, next to `keep` | API constant; Firestore flag | #18: pipeline setting. Same file as `keep`, one deploy changes both |
| 3 | How product reads it | New `Engine.tips_show` property (cached engine already loaded via `miti_engine()`) | API parses yaml itself | Keeps yaml parsing in engine; mirrors existing `line_comparison`/`requires_change_goal` properties |
| 4 | Validation | Load-time `1 <= show <= keep` | Runtime clamp | Fail fast; no silent clamp (no defensive code) |
| 5 | Old reports | Trimmed identically at serve time | Skip trim for versions with <=5 tips | No legacy branches; reports with <= `show` tips are untouched by slicing |
| 6 | Tips failure/refund | No change | Refund on `tips_failed` | #26 |
| 7 | Response schema | No OpenAPI change (list just shorter) | Add `tips_total` field | Not needed; nothing consumes it |

## Risks / Open Questions
- [RESOLVED: serve-time trim; eval never calls `getReport`] Eval isolation.
- [RESOLVED: verified `_degraded` path + `publish_report` call] Tips failure does not block the report; no refund change.
- [RESOLVED: grep, no PDF/export/other report reader] Only `getReport` serves reports to the product.
- [OPEN] Cleanest hook for `show`: step-signature param (ignored by step body, read via `Engine`) vs loader-level extraction before binding. Default: signature param plus load-time check. dev-code may pick the smaller diff; either satisfies the contract.
- [OPEN] "Best-first" is a prompt instruction only. Default: accept; SP08 eval already shows all kept tips, so quality of order can be eyeballed there.
- [DEFERRED] Showing all tips behind a flag or "show more" in web.

## Acceptance Criteria
- All 4 pipelines load with `keep: 7, show: 3`; a pipeline with `show: 0` or `show > keep` fails load with `ConfigError` (test).
- Engine test: 7 valid proposals yield 7 kept tips with ranks 1..7 (update `test_valid_three_to_five_ranked_with_real_offsets` and the `keep=5` calls at `test_llm_tips.py:93,208,300,369,381`); 8 proposals still cap at 7; `tips.validate` same.
- API test: a stored report with 7 tips -> `getReport` returns exactly the first 3 in rank order; a stored report with 2 tips returns 2; stored blob/artifact still hold 7.
- API test: report with `tips_failed` warning and 0 tips still returns 200 with empty `tips`.
- Eval check: eval backend/core tests pass unchanged and a loaded eval report shows 7 tips (existing eval tests green; no `show` reference under `eval/`: `grep -rn "tips_show\|show" eval` finds none for this setting).
- Web: no change needed; `ReportView` test with 3 tips passes.
- Only impacted tests run (engine tips + loader + engine property; API report route; eval compare loader smoke); full suite deferred to dev-ship/CI.
