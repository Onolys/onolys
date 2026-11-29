---
status: draft
summary: Eval compare UI cleanup — one nested report YAML per evaluation family, remove Counts/Head-to-head/±1/dot plots, Global ratings as a plain table, "Show data" in the per-line-agreement table style, one combo-chip picker on every tab and the line view, MITI legend from the engine protocol, "All" sessions in line view.
date: 2026-11-29
---
# PRD: 02 Eval UI cleanup

Repo/branch: Onolys/onolys-eval (`feat/eval-ui-cleanup` off main 8ab5703) · Depends on: none (Wave 1) · Owns: `backend/src/onolys_eval_backend/{reports.py,reports_routes.py,reports/*.yaml}`, `core/src/onolys_eval/metrics/{report_metrics,agreement,comparison,reliability}.py` (cuts only), `web/src/compare/**`, `web/src/ui/{ChartFrame,DataTable}.tsx`, snapshots/fixtures. Does not own: per-combo runs, multi-run compare, version panel, Global view, per-line table (SP03/SP04), per-slot metric (SP05a).

## TL;DR
Eval compare shows noise and a clumsy picker. Replace the three one-per-tab YAMLs with ONE nested file, cut Counts, Head-to-head, ±1 and dot plots, show Global ratings as a numbers table, restyle every "Show data" table after Deep dive "Line-level agreement", use the Deep dive chip picker on every tab (one shared selection, visible everywhere incl. line view), build the MITI code legend from the engine's `protocol.yaml`, and add an "All" session choice to line view. No metric maths changes; kept numbers stay identical in snapshots.

## Problem
| Gap | Evidence |
|---|---|
| Report = one YAML per tab, loader requires `report:` == file stem; no per-evaluation selection | [verified: `reports.py:60-69`; `reports/{overview,deep-dive,analysis}.yaml`; `reports_routes.py:list_reports`] |
| Noise: Deep dive `counts`, `miss-buckets`, `globals` dots; analysis `head-to-head`; ±1 column/chips | [verified: `reports/deep-dive.yaml`, `analysis.yaml`, `overview.yaml` leaderboard `globals_within_1`; `DotsPerItem.tsx:14`, `BarsGrouped.tsx:66,118`, `TableRanked.tsx:14`] |
| "Show data" is a flat Metric/Session/Combo/Value table, unlike the liked per-line table | [verified: `ChartCard.tsx` uses `chart.columns(props)` -> `flatColumns` in `helpers.tsx`] |
| Picker differs by tab: chips in Deep dive only; line view = selects + checkboxes; Overview/More analysis show no selection | [verified: `charts/ComboSelector.tsx`, `line/LineFilters.tsx`, `CompareApp.tsx` effectiveCombos] |
| `LINE_CODES` hardcoded, no legend; line session select has no "All" | [verified: `LineFilters.tsx:8`; `session_lines` route takes one sid] |

## Goals / Non-Goals
Goals: items in the owner's PR 2 list (brainstorm "PR 2"), nothing else. Non-goals: multi-run compare (SP03), changelog/version panel, Global view, per-line table (SP04), new metrics beyond the one replacement below, engine changes, YAML layout/side-by-side config, MITI-vs-other-evaluation content differences.

## Requirements
**R1 One nested report file per evaluation family.**
```yaml
evaluations: [miti, oneshot-single, oneshot-split]   # ids from constants.EVALUATION_IDS
title: MITI
tabs:
  - {id: overview, title: Overview, sections: [{id, title, caption, metrics, chart, collapsed}]}
```
- `reports/miti.yaml` replaces the three files; section shape unchanged (`collapsed` default false, title = collapse header, vertical stack).
- Loader: file id = stem; every `EVALUATION_IDS` entry must be claimed by exactly one file (load error otherwise); unique tab ids and section ids per file. Boot-time check, no runtime fallback.
- Routes: `GET /reports` returns `{evaluation, tabs:[{id,title}], codes}` for the run; `GET /reports/{tab_id}` evaluates that tab. File chosen server-side from the run's combo evaluation types (`combo.engine`); any mix inside one file's `evaluations` uses that file.
- Web: tabs come from the response; delete `reportTab` escaping/`reportOrder` and the built-in id map in `CompareApp.tsx`. Tab ids become `overview`, `deep-dive`, `more-analysis`; no old-URL aliases (rule 16).
- Deep dive keeps its bespoke reasoning roll-up footer keyed to tab id `deep-dive`; the bespoke selector header goes (R5).

**R2 Removals** (each deletion backed by repo-wide grep at coding time; rule 16):
- YAML sections: Deep dive `counts`, `miss-buckets` (How far off), `globals` dots; analysis `head-to-head`; leaderboard column `globals_within_1`.
- Web: `bars.grouped` modes `counts`, `buckets`, `pairs` (keep `items` if still used by `rationales`), `dots.per_item` chart entirely incl. `DotsPerItem.tsx`, `dotPlotLayout.ts`, its test and CSS, registry entry; `within_1`/`buckets` branches in `BarsGrouped.tsx`, `TableRanked.tsx` `PERCENT`, `helpers.tsx` labels.
- Core: metric `globals_within_1`, `head_to_head` + `head_to_head_rows`, `_bucket`/`buckets`/`within_1` in `agreement._cell`, `WithinOne`/`within_1` in `comparison.py` (+ CLI line in `run.py:111-113`), `count_bias`/`count_totals` if no section uses them after the cut [verified: used only by deleted `counts` section: grep at coding time]; their tests.
- **Overview ranking = exact match:** new metric `globals_exact` (share of global ratings equal to the human's, same session-balanced code path as the removed one, `==` instead of `<= 1`) takes the ±1 column's place; leaderboard default sort stays `count_error` asc (already exact-miss based), same sort for default combo ranking.

**R3 Global ratings = plain numbers table.** Replace `dots.per_item` section with `table.ranked` per-session mode fed by `global_ratings` (rows = session x 4 globals, columns = Human + one per combo, repeat mean shown as number; n/a with reason). Uses the same table style as R4.

**R4 "Show data" table style.** One shared `ComboValueTable` (extracted from `TableRanked` `PerCode`: item/code column + one column per combo with value and inline bar, notes footer) used by `PerCode` and by `ChartCard` for every chart's data twin. Chart defs supply a pivot spec (row key = item/session/metric, value fn, format) instead of `columns()`; `flatColumns` deleted. `ChartFrame`/`DataTable` stay generic primitives (also used by `run/UnitTable`, `SessionRatings`); only styling props needed by the table are added to `DataTable`.

**R5 Combo picker everywhere.** Move `ComboSelector` out of Deep dive to `CompareApp`, rendered above the tab panel on every tab incl. Line view and More analysis. One selection in URL `combos`, shared across tabs, drives every tab fetch. Default: top 3 by `count_error` (existing Deep dive/Line rule). Failed combos greyed/disabled, last-one-can't-be-deselected (existing). Line view: `LineFilters` loses lane checkboxes and combo select; cap `MAX_LANES=3` — in Line view unselected chips disable at 3 and extra shared selections are trimmed with a visible note. `ComboLegend` merges into the chips (same letter/label), no duplicate strip. State kept as `combos: string[]` of combo keys (SP03: keys can come from several runs; no run ids baked in).

**R6 MITI code legend from the engine.** Backend builds `codes: [{id,label,definition}]` from `Engine.load("miti").protocol().data["items"]` (kind=count, same call `formulas.py` already uses), plus UI-owned `none`/`multi` entries; returned by `GET /reports`. Web `CodeLegend` (collapsible, one component) shown in Line view and above tab content; code selects/chips in `LineFilters` use the same list; delete `LINE_CODES`. Display = code id uppercased + label.

**R7 Line view "All".** `state.session = 'all'` (default stays top-matched session). New `GET /compare/lines` returns the existing per-session payload for every session in the run (same builder as `session_lines`); UI renders one lane table per session under a session heading; code/prediction/only-disagree filters apply across all; `line-matches` jump with a confusion cell lands on "All" instead of the first match. Popup still opens per turn (turn ids are session-scoped: URL carries `session` + `turn`).

## Architecture
```
reports/miti.yaml --load_reports()--> {evaluation-id -> ReportFile}   (boot check: every EVALUATION_ID claimed once)
GET /reports            -> {evaluation, tabs[], codes[]}   (codes from engine protocol)
GET /reports/{tab}      -> {title, sections[], meta}       (unchanged payload per tab)
CompareApp: <ComboPicker shared> + tabs(from API) + <CodeLegend> -> ReportView | LineView(session|all)
ChartCard -> ComboValueTable (shared table style for every "Show data")
```

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Evaluation -> file mapping | One `miti.yaml` claiming all three ids via `evaluations:` list | One file per id; file named by id with fallback | All three ids parse via `_parse_common` into identical counts/globals [verified: `run_report.py:99`, `adapters.py`] so one tab set fits; no duplication; a future family = new file |
| 2 | Mixed types in a compare | Same file if all in its list; otherwise out of scope | Union of files | Today mixed oneshot+miti works (same metrics); cross-family is [DEFERRED] |
| 3 | Selection scope | One shared `combos` for all tabs | Per-tab selections | Owner: selected combos visible on every tab; simplest URL |
| 4 | Show data style | Shared `ComboValueTable` | Restyle `flatColumns` | Owner-chosen look is per-code x combo; flat rows cannot express it |
| 5 | ±1 replacement | New `globals_exact` | Drop globals from leaderboard; reuse `item_miss` buckets | Keeps a globals column; trivial same-path metric; lets `buckets` be deleted |
| 6 | Legend source | `GET /reports` `codes` from engine protocol | Hand copy; new endpoint | Rule 17; one call already needed |
| 7 | Tab URL ids | `deep-dive`, `more-analysis` | Keep `deep`/`more` aliases | Rule 16, no migration |

## Risks / Open Questions
- [OPEN] "Overview ranks on exact match" is ambiguous (leaderboard already sorts on exact-miss `count_error`). Default: sort stays `count_error`; ±1 column replaced by `globals_exact`. Confirm with owner if a different rank key was meant.
- [OPEN] Default selection top-3 now applies to Overview/More analysis too (previously all combos there). Default: accept; SP03 caps picks at 4 runs so it rarely bites.
- [OPEN] Cap on "All" sessions payload. Default: none beyond existing read limits (`max_runs`/`max_attempts` in `compare/source.py`).
- [OPEN] Legend wording: protocol has labels/definitions but no "Q"-style abbreviations. Default: uppercase id + label.
- [RESOLVED: engine unchanged, no version bump] Legend only reads `protocol.yaml`.
- [DEFERRED] Report files for non-MITI families (ADHD); SP05c/05d add `miti-parts`, `miti-jev` ids to `evaluations:` (or own files) when they ship. SP03 reuses picker/`combos` shape; compare loader interface is SP03's.

## Acceptance Criteria
- `load_reports()` loads `miti.yaml`; test fails if an `EVALUATION_IDS` entry is unclaimed or a tab/section id is duplicated; existing loader tests adapted; "new view is one YAML" test still passes.
- `GET /reports` returns tabs `overview, deep-dive, more-analysis` and `codes` containing all 10 protocol count codes with labels from the installed engine.
- Snapshots (`backend/tests/__snapshots__/test_reports`, 3 reports x scenarios) regenerated deliberately: for every kept metric, `value/n/of/best/na` identical to current snapshots (diff-checked); removed sections/keys absent; frontend fixtures `report-*.json` regenerated by same rule; `grep -rn "within_1\|head_to_head\|globals_within\|dots.per_item\|miss-buckets"` over core/backend/web (excl. snapshots history) returns nothing.
- Leaderboard shows `globals_exact`, no ±1 anywhere; Global ratings section renders a table (human + combo columns), no SVG dot plot.
- Every chart's "Show data" renders `ComboValueTable` (test per chart type).
- Picker chips visible on all four tabs incl. More analysis and Line view; selection survives tab switch via URL; line view cannot exceed 3 lanes.
- Legend renders in Line view and tabs from API data; `LINE_CODES` gone.
- Line view "All": lists lines from every session of the run; filter code=gi/prediction=none shows mismatches from all sessions.
- Tests only for changed code: backend `test_reports*.py`, core metric tests for `globals_exact` + removals, web tests for CompareApp, picker, ComboValueTable, LineView/LineFilters, legend.
