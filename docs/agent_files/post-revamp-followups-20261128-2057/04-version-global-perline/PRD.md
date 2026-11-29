---
status: draft
summary: Eval shows engine version (engine-vN + git sha) per run, a changelog popup when compared runs differ in version, a MITI Global view (human vs model scores, reasons, tips), a per-session line-agreement table, and each line's model reason inline; eval pin bumped to onolys main.
date: 2026-11-29
---
# PRD: 04 Engine version + changelog, Global view, per-line table, inline reasons

Repo/branch: Onolys/onolys-eval (`feat/version-global-perline`, off main after SP03) · Depends on: 01 (engine `engine_version()`/`changelog()`, merged to onolys main), 03 (run docs, `runs/versions.py` seam, `?runs=` compare), 02 (shared picker, tabs from API, line "All") · Owns: `pyproject.toml` + `uv.lock` pin, `backend/.../runs/versions.py`, new `backend/.../engine_changelog.py`, `reports_routes.py` (new routes + lane reasons only), `core/.../summary/run_report.py` (parse tips), `core/.../metrics/{line_table.py,line_drilldown.py}`, `web/src/compare/{GlobalView,LineTable,EngineChangesDialog}.tsx`, `line/{LaneTable,LineFilters}.tsx` (reason cells), `Runs.tsx` (version cell format only), `backend/Dockerfile`/`deploy-eval.yml` smoke line. Does not own: run doc shape/guard (SP03), report YAML (SP02), per-slot metric (SP05a).

## TL;DR
SP03 left a one-function seam for "which engine made this run". Fill it with the engine's own integer version (`engine-vN`) and the pinned git sha, bump the eval pin so the engine exposes a changelog, and show the accumulated changelog when selected runs differ. Add the Global view tab and a per-session agreement table (both reuse stored report data and existing line maths) and print each line's model reason in the line view. No metric maths changes.

## Problem
| Gap | Evidence |
|---|---|
| Run version is not an engine version; `engine_identity()` is a stub body | `[verified: SP03 PRD R4; today runs/create.py:136-137 stores protocol version + eval sha]` |
| Eval pins engine at 6d81bbb1, which has no `changelog()` (SP01 adds it) | `[verified: pyproject.toml:11-12; uv.lock "onolys-engine" 0.1.0]` |
| Global scores/reasons only reach UI via a 50-row paged `/reasoning` feed, no tips | `[verified: reports_routes.py:106-146; ParsedRun has no tips: summary/run_report.py:44-55]` |
| No per-session agreement overview; clicking into a session is blind | brainstorm PR 4 |
| Line reasons only in click popup | `[verified: web/src/compare/line/LinePopup.tsx (Snippets); LaneTable.tsx cells show codes only]` |

## Goals / Non-Goals
Goals: brainstorm PR 4 as locked. Non-goals: engine/metric maths, non-MITI Global/per-line (ADHD later), editing changelog from eval, showing human reasons/notes inline (popup keeps them), tips filtering by global, migration of old runs.

## Requirements
**R1 engine_identity + pin.** `runs/versions.py:engine_identity() -> {engine_version: int, engine_git_sha: str|None}`: `engine_version` = `onolys_engine.engine_version()` (SP01); sha = `vcs_info.commit_id` of the installed dist's `direct_url.json` (`importlib.metadata`). Called only at run creation/re-run (SP03 unchanged). Run docs store the int; web renders `engine-v{N}` and sha (short, full in tooltip/details). Bump both `rev`s (`onolys-engine`, `onolys-api`) from `6d81bbb1` to onolys main tip after SP01 merges, `uv lock --upgrade-package onolys-engine --upgrade-package onolys-api`; re-grep eval for `not_official_miti_coding|citation|reflection_before_client_speech` (SP01: none in code), run affected tests. Deploy smoke (`deploy-eval.yml:153`) additionally asserts `engine_identity()["engine_git_sha"]` equals the pyproject rev and `engine_version() >= 2`.
**R2 Runs page.** SP03 R8 already has the "engine version" column; SP04 only formats it (`engine-vN`, sha tooltip). Compare labels disambiguate on `engine-vN` (SP03 R9 rule).
**R3 Changelog dialog.** In compare, when selected runs have >1 distinct `engine_version`, `ComparisonHeader` shows chip "Engine differs: engine-v1 to engine-vN" (example) + button "Show changes" opening `EngineChangesDialog`. Range = (min, max] over selected runs. Dialog: `Select` (from `@onolys/common`) listing each version in range newest first plus "All changes" (default); body = entries with `[Engine]`/`[Protocol]` tag chips, date, text. Same-version runs: no chip. Runs on a version missing from the installed engine's changelog (should not occur) show the entries found plus a note.
**R4 Changelog route.** `GET /v1/engine/changelog?after=a&upto=b` -> `{installed:N, entries:[{version,date,lines:[{tag,text}]}]}` from `onolys_engine.changelog()`, filter `a < v <= b`; 422 if `a>=b` or non-int. Auth like other routes.
**R5 Global view.** New tab `global` appended in web beside Line view (not YAML; bespoke like Line view). Controls: session select (`All` or one; shares URL `session` with Line view), combos = the shared picker (all selected runs, up to 4, no 3-cap), global filter chips `cct, sst, partnership, empathy` (default all four; URL `globals`). Content per session: table of Human + one column per run (score per repeat, e.g. `3 / 4`), rows = chosen globals; under it per run: each chosen global's reason (+ verified evidence quotes) per repeat, then that run's tips (rank, title, item, observation, quote, alternative, why it matters). In "All": score matrix first (sessions x globals), per-session reasons/tips in collapsed sections. Non-MITI-global runs: n/a with reason. Route `GET /v1/compare/globals?runs=&combos=&session=<sid|all>&globals=` -> `{sessions:[{session_id, human:{gid:int}, runs:{run_key:[{repeat, globals:{gid:int}, reasons:{gid:{reason,withheld,evidence[]}}, tips:[...]}]}}]}`; unsupported key -> 422 `invalid_filter`; transcript-changed sessions skipped like `session_lines`.
**R6 Tips parsing.** `ParsedRun.tips: tuple[Tip,...]` filled in `_parse_common` from `body["tips"]` (fields as engine `Tip`: title, rank, item_id, observation, quote{turn_id,text}, alternative, why_it_matters). Plain dataclass, no validation beyond shape; a malformed tip drops only itself.
**R7 Per-line table.** Collapsible "Agreement by session" panel at the top of Line view. Rows: each session + `All`; columns Human | each selected run; cell = `line_accuracy` % and `n lines` (`aligned`), Human column = `n` human-coded clinician lines (reference). Click row -> `session=<sid>` (All row -> `session=all`, SP02 R7); current row highlighted. Route `GET /v1/compare/line-table?runs=&combos=` -> `{rows:[{session_id|"all", human:{aligned}, runs:{key:{value,aligned,na?}}}]}`. Per-session cell = `compute_line_metrics([session], combos, codes, dataset)` `.combos[key].line_accuracy/.aligned`; All row = existing `line_result(data)` (paired cohort, session-balanced, same number as Overview `line_accuracy`). No new maths; `metrics/line_table.py` is composition only. Runs without line output show `no line output`; no human labels -> panel hidden with the existing `missing` note. MITI only; code constant `LINE_TABLE_EVALUATION = DEFAULT_EVALUATION`, no YAML.
**R8 Inline reasons.** `session_lanes` gains `reasons[turn_id]` per combo: list per repeat of `[{code, rationale, withheld}]` (from `run.parsed.instances` + `rationales`; reuses `_snippet` shape). `LaneTable` renders under each combo chip a muted line `code: reason` (repeat-prefixed `r1`, `r2` when repeats>1, "reason withheld" when empty). `LineFilters` gets a "Show reasons" switch (default on, local state). Popup unchanged. Flows through SP02's "All" payload because it uses the same builder.

## Architecture
```
engine_identity()  --run create--> run doc {engine_version:int, engine_git_sha}
GET /v1/engine/changelog -> onolys_engine.changelog()   (installed pin holds all older entries)
compare header: runs' engine_version set -> Dialog(range) -> /engine/changelog
GET /v1/compare/{globals,line-table}?runs=&combos=  -> CompareLoader (SP03) -> ParsedRun(+tips) / compute_line_metrics
LaneTable <- session_lanes(..., reasons)
```
New backend modules load through the SP03 compare loader (no new storage, no new indexes).

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Version storage | Int N (`engine-vN` on display) | String `0.N.0`; both | SP01 contract; ints range-compare trivially; one value |
| 2 | Changelog source | Backend route over installed `changelog()` | Bundle copy in web; read file | Engine owns format+parser (SP01 D6); no copy to drift; newest install has all history |
| 3 | Changelog UI | Dialog from header chip (`@onolys/common` Dialog+Select) | Docked side panel | Common has no sheet (rule 15); design rule 2 puts details in a popup |
| 4 | Range | (min, max] over all selected runs | Pairwise | One panel for 2-4 runs |
| 5 | Sha source | `direct_url.json` `vcs_info`, no fallback code | Env `ENGINE_GIT_SHA` stamped at build | Rule 16; smoke test proves presence; add fallback only if smoke fails |
| 6 | Global view data | Each run's stored report via new route | Reuse `/reasoning` | Needs scores+tips, not paged snippets |
| 7 | Global view models | Shared combo picker, no separate selector | Own multi-select | Owner: one picker everywhere (SP02 R5) |
| 8 | Tips | Shown whole per run, not filtered by global | Filter on `item_id` | Tips target behaviours too; filtering hides them |
| 9 | Per-line table home | Top of Line view | Own tab | Clicking a row lands in the view below it; no extra tab |
| 10 | All row | Existing paired-cohort `line_result` | Mean of rows | Matches Overview number; zero new maths |
| 11 | Inline reasons | On by default, switch to hide | Always on; clamp | Reasons are the point; hide for dense reading |

## Manual steps
None owner-only. Agent: after SP01 merges, take its merge sha as the pin; at SP04 deploy repeat SP03's purge (runs created between SP03 and SP04 deploy hold string versions; no compat, rule 16), unless both deploy back to back.

## Risks / Open Questions
- [OPEN] `direct_url.json` `vcs_info` in the uv `--no-editable` Docker install. Evidence: uv git installs write it locally `[verified: onolys_engine dist-info in an eval venv]`. Default: smoke assertion in deploy; add `ENGINE_GIT_SHA` build-arg fallback only if the smoke fails.
- [OPEN] Size of Global "All" payload (sessions x runs x repeats x reasons+tips). Default: no cap, one request, collapsed render; revisit with real data.
- [OPEN] Pin target: onolys main may already hold later engine versions (05b, 06a, 05c). Default: bump to main tip at coding time; extra entries just appear in changelog; fix eval fixtures only if tests break.
- [OPEN] Repeats >1 in Global/line reasons: default show every repeat, labelled; no averaging of reasons (scores show per repeat, no mean).
- [RESOLVED: SP03 R8] Runs-page version column already listed there; SP04 formats only.
- [DEFERRED] Non-MITI Global/per-line (ADHD); human reasons inline.

## Acceptance Criteria
- Pyproject + lock pin new rev for both onolys deps; `from onolys_engine import changelog, engine_version` works in eval venv; no code reads removed report fields.
- New run doc has `engine_version == onolys_engine.engine_version()` (int) and a 40-hex `engine_git_sha` equal to the pin; deploy smoke asserts it.
- `GET /v1/engine/changelog?after=1&upto=3` returns v2 and v3 only; `after>=upto` -> 422.
- Compare of runs on v1 and v3: chip and dialog list v3 and v2 (not v1), tags shown, dropdown selects one; same-version runs: no chip.
- Global view: session `All` and single session, models 1-4, one or four globals; Human column and per-repeat scores match `session_lines.globals`; reasons and tips from stored report shown; run with null global -> n/a.
- Line table: per-session cell values equal `line_accuracy` of that session alone; `All` equals Overview `line_accuracy` for the same combos; row click sets `session` and shows lanes; no-line-output run shows the note.
- Line view: every combo cell with an instance shows its reason; empty rationale shows "reason withheld"; switch hides all reasons; popup still opens.
- Tests (changed code only): `test_versions`, changelog route, `run_report` tips parse, `line_table`, `session_lanes` reasons, globals route; web `EngineChangesDialog`, `GlobalView`, `LineTable`, `LaneTable`, `compareUrl` (`globals` key).
