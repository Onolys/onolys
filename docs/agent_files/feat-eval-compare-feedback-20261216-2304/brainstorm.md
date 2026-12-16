---
status: approved
summary: Eval Compare page cleanup from recorded UI feedback (annotate-2026-12-16T22-08-35-824Z) — brainstorm only, not built
date: 2026-12-16
---

# Brainstorm — Eval Compare page feedback

## TL;DR
The user recorded UI feedback on eval.onolys.com Compare. Decided: simplify the header into a task line plus one run-selector box, merge Deep dive into Overview, remove most secondary sections (verdict, heatmap, slot, rationales, roll-up, baseline, global ratings), strip sub-text under numbers, redesign Line-level agreement and Confusion, and clean up the Session view table and line dialog. Nothing is built yet; next step is dev-design / dev-code on explicit go.

## Problem
The Compare page repeats information (A/B legends, Show data tables, Verdict), shows sections the user cannot interpret (heatmap, rationales, reasoning roll-up, slot agreement), and the line view adds noise (turn numbers, Inspect buttons, speaker tags, run hashes) without useful context around a graded line.

Source: recording `annotate-2026-12-16T22-08-35-824Z` in `~/ui-feedback/`.

## Decision log
| Decision | Alternative rejected | Why |
|---|---|---|
| Header: "Task: MITI coding" line, then one checkbox box; each run chip shows engine + config | Engine + version tile with dropdown | User: keep checkboxes, combine into one box (user) |
| Unchecked runs stay visible, unchecked | Remove from list/URL (current) | User wants to re-check (user) |
| Back link follows origin (History or Run) | Always "Back to run" | User (user) |
| Remove Code legend everywhere | Keep collapsed | "Doesn't make sense to me" (user) |
| A/B legend only in header box | Legend under each section | Already defined up top (user) |
| Tabs: Overview (Deep dive merged), More analysis, Session view, Global view | Five tabs | Not much left in Deep dive; Line view renamed (user) |
| Remove Show data everywhere | Keep | Repeats table above (user) |
| Remove Verdict (both tabs) | Keep | Visible from leaderboard (user) |
| Remove Metric heatmap | Keep with caption | User confused by it; chose remove (user) |
| Remove all slot-level things incl. leaderboard slot columns | Keep slot columns | User (user) |
| No sub-text under numbers anywhere; keep ★ best | Remove ★ too | User kept ★ best (user) |
| Line-level agreement: F1/R/P single-select; bar + plain number per run column; header = run letter | Pills, P/R sub-text | User (user) |
| Confusion: open by default; Rows and Columns pickers each list Human + every run; default Rows=Human, Columns=first run with line output; click cell → lines | Single A/B chip toggle, "Show lines" text | User wants any pair incl. same-vs-same (user) |
| Remove Rationales, Reasoning roll-up, Global ratings (Deep dive) | Keep | User (user) |
| More analysis: remove Verdict and Human baseline | Keep | User (user) |
| Merge Cost-vs-count-error and Error-vs-session-length into one scatter, Y=count error, X toggle Turns/Words/Cost | Separate charts | Common Y axis (user) |
| Count error by interview always shown | Collapsed | User (user) |
| Reliability kept with one-line caption | Remove | User asked what it meant; kept (Claude's call on caption) |
| Agreement by session kept, percentages only | Remove | User (user) |
| Remove Session globals from Session view | Keep | User (user) |
| Line dialog context: 2 full P+C exchanges before and after | 3 interactions / rows regardless of speaker | User (user) |
| Global view reason boxes collapsed by default | Open | User (user) |

## Design

### Header (`eval/web/src/compare/ComparisonHeader.tsx`, `ComboSelector.tsx`, `CompareApp.tsx`)
1. Plain line "Task: MITI coding"; Task and Engine + version tiles removed.
2. One box with run checkboxes; each chip e.g. "A · miti · claude/claude-sonnet-5-5/medium (engine-v34) · Run 1".
3. Unchecked runs stay visible and re-checkable.
4. Back link: from History → "Back to history"; from Run → "Back to run".
5. Code legend removed (`compare/CodeLegend.tsx`).
6. Per-section "A = …, B = …" lines and "n/a – no line-level output" footnotes removed.

### Tabs
Overview (Deep dive merged), More analysis, Session view (renamed from Line view), Global view.

### Overview (`eval/backend/src/onolys_eval_backend/reports/miti.yaml`, `compare/report/ReportView.tsx`, `compare/report/charts/*`)
7. Leaderboard: no Show data, no slot accuracy / slot macro F1, value or "n/a" only; ★ best stays.
8. Removed: Verdict, Metric heatmap, Global ratings, Slot-level agreement, Rationales, Reasoning roll-up (`compare/charts/ReasoningRollup.tsx`).
9. Line-level agreement: one-line explanation; F1 / R / P single-select; bar + plain number per run column (header A, B); no P/R sub-text, no Show data.
10. Confusion: open by default; Rows and Columns pickers (Human + every run with line output, any pair); default Rows=Human, Columns=first run with line output; click a number to see those lines; no "Show lines" text, A/B chip or Show data.

### More analysis
11. Verdict and Human baseline removed.
12. One scatter: Y=count error, X toggle Turns / Words / Cost (`compare/report/charts/ScatterXY.tsx`).
13. Count error by interview always shown.
14. Reliability kept with caption — Same MITI level: how often the run's Technical / Relational proficiency level matches the human's; Repeat agreement: how often a run's repeats give the same answer. No sub-text; ★ best stays.

### Session view (`compare/LineView.tsx`, `compare/LineTable.tsx`, `compare/line/LaneTable.tsx`, `compare/line/LinePopup.tsx`, `compare/line/SessionRatings.tsx`)
15. Agreement by session kept, percentages only (no "27 lines", no "no line output").
16. Session globals removed.
17. Line table: no Turn column, Inspect button, Disagrees tag or Speaker column; row click opens dialog; codes as plain text; empty/no output = "—"; reason under the code without "sr:" prefix.
18. Line dialog: no "Turn t1" title/subtitle, run IDs, or "0 of 1 repeats agree"; conversation as "P:" / "C:" lines, 2 full exchanges before and after, graded line softly highlighted; then Human code in a box, A code + reason, B code + reason.

### Global view (`compare/GlobalView.tsx`)
19. Global filter chips removed; all 4 globals shown.
20. Each run's Reasons box has a ▾ toggle, collapsed by default.

## Goals, non-goals, anti-goals
- Goals: less repetition, only sections the user understands, line dialog that shows conversation context.
- Non-goals: new metrics or backend scoring changes beyond removing unused sections; deploying.
- Anti-goals: leaving dead code or compat shims for removed sections; any sub-text under numbers other than ★ best.

## Open risks
- Removing sections may orphan backend metrics/tests — check core/backend usage before deleting.
- Confusion with two arbitrary axes (e.g. A vs B) needs line-level output for both sides — runs without it are not offered.
- Unchecked-run persistence needs a URL design that keeps the candidate list — verify with compareUrl tests.
