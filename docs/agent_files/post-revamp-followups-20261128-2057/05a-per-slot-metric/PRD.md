---
status: draft
summary: Eval-only per-slot metric (one slot = one MITI code in one volley, merged with the engine rules) so volley coders and parts coders compare fairly; per-utterance agreement already exists as line metrics (turn grain, no text overlap needed).
date: 2026-11-29
---
# PRD: 05a Per-slot metric

Repo/branch: Onolys/onolys-eval, `feat/slot-metric` (off main after SP02) · Depends on: 02 (nested `reports/miti.yaml`, `ComboValueTable`) · Owns: `core/src/onolys_eval/metrics/slots.py` (new), `core/src/onolys_eval/metrics/{report_metrics.py (data.slot_result only)}`, `backend/.../reports/miti.yaml` (new section + leaderboard columns), tests, snapshots. Does not own: engine, parts splitter (SP05b), `miti-parts`/`miti-jev` evaluations (SP05c/d), `LINE_EVALUATIONS` gate extension (SP05c).

## TL;DR
Today eval compares codes per turn (`line_*`) and per session count. Neither answers "did the coder put the right code in each volley slot", the unit MITI actually counts. Add three metrics, `slot_accuracy`, `slot_macro_f1`, `slot_detail`, computed on ONE fixed volley segmentation built from the transcript, with the human's and the model's per-turn codes merged by the engine's own protocol rules. Because both sides are re-merged on the same volleys, a parts coder and a volley coder score on identical slots. No engine change, no metric-maths change to existing metrics.

## Problem
| Gap | Evidence |
|---|---|
| No metric at the counting unit (volley x code) | [verified: `metrics/lines.py` scores per turn; `counts` metrics score session totals] |
| Model tags carry no volley id | [verified: report `Instance(id, turn_id, start, end, quote, rationale)`, `report/base.py:42`; eval `Instance(ref, code, turn_id, quote)`, `summary/run_report.py`] |
| Engine volleys are model-dependent after coding: `segment.split_on_reflection` rewrites `volley_id` from the coded reflections | [verified: `steps/segment.py` `split_on_reflection`] so the engine's final volley ids differ per run and cannot be a shared yardstick |
| Human gold has no volleys, only per-turn code sets (no offsets) | [verified: `gold.py:70` `UtteranceCodes(turn_id, codes, note)`; `gold_view.LineLabel`] |

## Goals / Non-Goals
Goals: a volley-grain agreement number per combo that is comparable across `miti`, `miti-parts`, `miti-jev`; per-code P/R/F1 in the existing table style; tests. Non-goals: engine changes (no `volley_id` on report instances); confusion matrix / drill-down popups for slots; changing `line_*`, `counts`, globals metrics; Cohen's kappa; new dataset labels.

## Requirements
**R1 Slot definition.** Slot = `(volley, code)` for `code` in the labeled universe L (`codes_labeled`, same as lines). A slot is positive when the volley carries the code after merging. Merge rules (reused from the engine, not rewritten): at most one of each code per volley (`max_per_unit`), CR beats SR (`exclusive_group reflection`, precedence `[cr, sr]`), one persuasion slot (`persuade_permission` beats `persuade`). [verified: `protocol.yaml:86-104`; `scoring/counts.py` `_max_per_unit`, `_exclusive_group`]
**R2 Fixed volleys.** Per session, volleys = engine `build_volleys` over the session's span-selected turns (clinician = `subject`), parameters read from the `miti` pipeline's `segment.volleys` step (`min_other_words 3, min_other_chars 6, break_on [question]`), not copied. Pre-split volleys only (no reflection split): that split depends on a coder's output, so it cannot be shared with the human. [verified: `evaluations/miti/pipeline.yaml`; `build_volleys` takes `list[RoleTurn]`]
**R3 Merge both sides identically.** For the human and for each repeat of each combo: per-turn code set masked to L -> one synthetic engine `Instance` per (turn, code) with `volley_id` = fixed volley and distinct dummy offsets -> `apply_rules(instances, protocol rules without one_code_per_utterance)` -> positive slots = counted `(volley, code)`. `one_code_per_utterance` is skipped because gold turns can legitimately hold several codes and offsets do not exist. Model side reads `ParsedRun.turn_codes` (counted instances only), so parts coders need no change: their parts carry `turn_id`.
**R4 Aligned volleys.** A volley is scored iff every clinician turn in it has a gold row (same alignment idea as `lines.aligned`); other volleys are dropped and counted in `extra.skipped_volleys`. Same cohort as lines: sessions paired on all selected combos, `data.line_sessions`.
**R5 Metrics** (registered like `line_*`, `better: higher`; same session-balanced, repeat-averaged conventions: each repeat alone, mean over repeats, sessions count equally, None skipped).
| id | value | definition |
|---|---|---|
| `slot_accuracy` | share | aligned volleys whose merged code set equals the human's (volley-grain twin of `line_accuracy`; negatives count: all-empty = match) |
| `slot_macro_f1` | mean F1 | mean over L of per-code F1 on slots |
| `slot_detail` | = `slot_accuracy` | `extra`: `per_code{code:{p,r,f1}}`, `macro_f1`, `aligned` (volleys), `skipped_volleys`, `lane`, `codes_labeled`, `missing` — exact shape of `line_detail.extra` so `table.ranked per_code` renders it unchanged [verified: `TableRanked.tsx:66` reads `extra.per_code`] |
n/a reasons reuse `lines.py` strings (no human line labels, `NO_LINE_OUTPUT`, no aligned volleys). Per-cell accuracy over all (volley, code) cells is NOT offered: negatives dominate and inflate it.
**R6 Per-human-utterance agreement = existing line metrics.** The human unit is a gold turn row (no sub-turn offsets), model tags are keyed by `turn_id` (parts included), so per-utterance agreement is `line_accuracy`/`macro_f1`/`line_detail` already; nothing new. SP05c/05d must keep emitting `turn_id` on every counted instance; SP05c extends the line-output gate (`no_line_output`'s `engine != DEFAULT_EVALUATION`) to its new ids.
**R7 Where shown** (in SP02's `reports/miti.yaml`): Overview leaderboard gains `slot_accuracy`, `slot_macro_f1` columns after `macro_f1`; Deep dive gets a section `slots` ("Slot-level agreement", caption "one code position per volley; volleys are fixed from the transcript so volley and parts coders compare on the same slots") with `metrics: [slot_detail]`, `chart: {use: table.ranked, with: {per: per_code}}`, right after `lines`. "Show data" uses `ComboValueTable` automatically (SP02). No heatmap.
**R8 Multi-run.** Metrics take opaque combo keys (SP03: key = run id), so comparing a `miti` run with a `miti-parts` run needs no extra code.

## Architecture
```
TurnView[] --wrap as RoleTurn--> build_volleys (params from miti pipeline) --> {turn_id: volley_id}
human turn codes ┐                                              ┌ positive slots (human)
model turn_codes ┴-> synthetic Instances -> engine apply_rules -┴ positive slots (per repeat)
slots.compute(sessions, combos, L) -> SlotMetrics -> data.slot_result (cached like line_result) -> 3 metrics
```
`LineSession` is unchanged (volley map derived inside `slots.py` from `turns`), so no constructor churn.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| 1 | Volley source | Fixed pre-split volleys from transcript | Engine post-split ids; re-split using each side's codes | Post-split depends on the coder; not shared, so unfair |
| 2 | Volley ids on model tags | Not needed; derived eval-side | Add `volley_id` to report Instance (engine change) | Brainstorm: eval-only; ids would be post-split anyway |
| 3 | Merge logic | Engine `apply_rules` on synthetic Instances, protocol rules | Re-implement merge in eval | Rule 17; no drift when protocol changes |
| 4 | Headline | Exact set per volley + macro-F1 | Per-cell accuracy; kappa | Cell accuracy inflated by negatives; matches `line_*` style |
| 5 | Utterance alignment | `turn_id` equality; no text overlap, no rapidfuzz | Fuzzy text match | Gold is per turn and parts carry `turn_id`; fuzzy adds error for nothing |
| 6 | Output shape | Mirror `line_detail.extra` | New chart type | Reuse chart, rule 15/17 |
| 7 | Unlabeled volleys | Skip whole volley, report count | Score labeled turns only | Partial volleys would fake negatives |

## Risks / Open Questions
- [RESOLVED: use `turn_id`] Brainstorm said "merge part tags per utterance by text overlap"; gold has no sub-turn rows, so overlap is unnecessary. [verified: grep 'rapidfuzz' → only transitive dep via engine in `uv.lock`, not an eval dep]
- [OPEN] `build_volleys` is not in the engine's public API (`public.py`), and `RoleTurn`/`TranscriptTurn` must be built from `TurnView`. Default: import from `onolys_engine.steps.segment` / `onolys_engine.state` behind one eval wrapper with a test pinning behaviour (SHA-pinned dep); ask SP05b to export it publicly only if it already touches `segment.py`.
- [OPEN] Pipeline params access (`Engine.load("miti").pipeline.entries`/`raw`) not exercised in eval yet. Default: read once at import-time from `Engine.load("miti").pipeline.raw`; verify shape at coding.
- [OPEN] Coarser volleys than engine's final ones (no reflection split) mean slot scores differ slightly from what a coder's own counts imply. Default: accept, document in the section caption.
- [DEFERRED] Slot confusion matrix; per-slot popup in line view; AnnoMI/Welivita volley semantics (turn-level gold, volleys still apply).

## Acceptance Criteria
- `slots.py` unit tests (pure, hand-built turns): (a) two SR in one volley -> one slot; (b) SR+CR in a volley -> only CR; (c) persuade + persuade_permission -> permission only; (d) human and model with identical turn tags -> accuracy 1.0, F1 1.0 for present codes; (e) parts-style model tags (several codes on one turn, one volley) merge to the same slots as the equivalent volley-style tags; (f) unlabeled clinician turn drops its volley and increments `skipped_volleys`; (g) repeats averaged, sessions balanced; (h) no-line-output engine -> n/a with `NO_LINE_OUTPUT`; (i) no gold line labels -> n/a.
- Volley wrapper test: boundaries match `build_volleys` for a transcript with a client question reply and a facilitative short client turn.
- `slot_detail.extra` keys equal `line_detail.extra` keys (test) so the per-code table renders without web changes.
- `reports/miti.yaml` loads with the new section; report snapshots regenerated deliberately: existing metric rows unchanged, new `slot_*` rows/section added (diff-checked); a `miti`-vs-`miti-parts` style fixture (two combos, different tag granularity, same slots) shows equal slot scores.
- No change under `onolys` repo; no new dependency in `core/pyproject.toml`.
- Tests only for changed code: `core/tests/metrics/test_slots.py`, `test_registry.py` (new ids), backend `test_reports*.py` snapshots.
