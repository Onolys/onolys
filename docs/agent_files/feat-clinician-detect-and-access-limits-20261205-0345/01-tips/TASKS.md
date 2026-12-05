---
status: draft
summary: Keep 7 tips, add pipeline `show: 3`, trim to `show` at serve time in the API
date: 2026-12-05
---
# Tasks: Tips: keep 7, show 3 (SP01)
Source of truth: 01-tips/PRD.md. Engine keeps up to 7 valid tips and validates a new `show` setting. The product API trims to the first `show` at serve time. Stored reports and eval stay untouched. CI (prod-ci, eval-ci) already runs the engine, API and eval suites, so no CI task.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Engine: keep 7, `show` setting, load-time validation | none | todo |
| 2 | API: trim tips at serve time | 1 | todo |
| 3 | Docs and eval isolation check | 2 | todo |

## Task 1 — Engine: keep 7, show 3
What it is / what it means: Today `keep` is both pool size and display size. Pool becomes 7; a new `show` says how many the product displays. (PRD Req 1, 2, 6; Decisions 2, 3, 4.)
What changes at a high level: `keep: 7, show: 3` in the 4 `pipeline.yaml` files (incl. `tips.validate` in oneshot-single). Both tips steps accept `show`. The engine loader validates integer `1 <= show <= keep` (`ConfigError` at load). New `Engine.tips_show` property reads it, mirroring `requires_change_goal`. Fix the "first five" docstrings.
Done when: tests first. `test_llm_tips.py`: 7 valid proposals give 7 kept tips ranked 1..7 (update `test_valid_three_to_five_ranked_with_real_offsets` and the `keep=5` calls); 8 proposals cap at 7; `tips.validate` the same. Loader test: all 4 pipelines load; `show: 0` and `show > keep` raise `ConfigError`. Engine test: `tips_show == 3`. Only these engine tests run.

## Task 2 — API: serve first `show` tips
What it is / what it means: The product shows 3 tips while the stored report keeps all 7. (PRD Req 3, 4, 5; Decisions 1, 3, 5, 6, 7.)
What changes at a high level: `get_report` in `routes/runs.py` returns `report["tips"][:miti_engine().tips_show]`. No stored data, blob, artifact, refund or schema change. Old reports are trimmed the same way.
Done when: tests first, in the API report route tests. A stored report with 7 tips returns the first 3 in rank order. A report with 2 tips returns 2. A `tips_failed` report with 0 tips returns 200 with empty `tips`. The stored doc, blob and artifact still hold 7. Only the report route tests run.

## Task 3 — Docs and eval check
What it is / what it means: Public API doc matches the new behaviour. Eval must be unaffected. (PRD Owns; Req 4; Acceptance, eval check.)
What changes at a high level: Update `docs/onolys/reference/public-api.md` (report returns the first `show` tips; `show` is set in `pipeline.yaml`). No eval code change.
Done when: the doc is updated per `docs/rules/docs-rules.md`. `grep -rn tips_show eval` finds nothing. The eval compare loader smoke test and the existing eval backend/core tests pass unchanged. Web `ReportView` test with 3 tips passes.
