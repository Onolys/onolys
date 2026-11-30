---
status: implemented
summary: Dedicated MITI reflection judge (SR vs CR) as a pipeline step after code batches; checklist-then-label on the manual's own CR markers; offline evaluation on saved run B before any pipeline run.
date: 2026-11-29
---
# Reflection judge (SR vs CR)

## Problem
CR coded as SR is the largest error bucket: 38 lines across the 12 CASAA practice sessions in
the baseline, and 37 with the manual contrast sets. Where the engine and the human both code a
reflection, they agree on SR vs CR 59% of the time (n=107). The human coders use CR about twice
as often as SR (177 vs 92 across 20 sessions). The engine's misses are confident ("restates,
adds nothing"), not undecided. Word overlap with the client turn doesn't separate SR from CR, so
the boundary is semantic.

## Decisions (brainstorm round 1, user, 2026-11-29)
| # | Decision | Choice | Why |
|---|---|---|---|
| 1 | Output | **Checklist, then label.** The judge reports the manual's CR markers for the line, then SR or CR | Auditable; stays on the manual; no threshold fitted to one coder |
| 2 | Context per reflection | **Client turn(s) before + the clinician's full turn + the client's reply after** | Matches the manual's own SR/CR examples (client statement → reflection); short and cheap |
| 3 | Evaluation | **Offline on saved lines first**, then B + judge as a full run only if it helps | Cheapest path to a measured answer |
| 4 | Human ceiling | **Not now** | Judge success measured against CASAA labels only; reported as such |

## Defaults chosen (not yet discussed; change if needed)
- **Placement:** a new step `llm.judge_reflections` right after `llm.code_batches` and before
  `segment.split_on_reflection`. It only switches `sr` ↔ `cr` on already-located instances.
  It never changes quotes, other codes, or what counts as a reflection.
- **Default:** CR only when at least one manual marker is named *with a short reason tied to the
  client's words*; otherwise SR ("When a coder cannot distinguish between a simple and complex
  reflection (including for summaries), the default is to code a Simple Reflection", manual p.22).
- **Prompt content, manual only:**
  - SR (p.20) and CR (p.21) definitions;
  - the four SR/CR contrast sets (Speeding Tickets, Controlling Blood Sugar, Mother's
    Independence, Smoking; pp.21–22);
  - the series-of-reflections note (p.22);
  - the reflection-plus-question note (p.23).
- **Markers** (quoted from p.21):
  - "add substantial meaning or emphasis"
  - "emphasize a particular part of what the client has said to make a point or take the
    conversation in a different direction"
  - "add subtle or very obvious content to the client's words"
  - "combine statements from the client to form summaries that are directional"
- **Batching:** one call per session (or per code batch), all reflections in it as numbered
  items, each with its own short context. The prompt prefix is cached.
- **Model:** the code route (Claude Sonnet 5.5).

## Offline evaluation plan
1. **Inputs:** run B's saved instances (12 sessions) whose code is `sr` or `cr`, plus their
   context from the cached transcripts.
2. **Judge calls only:** about 200–250 items in 12 calls. Estimated cost ≤ $0.50; cap $1 in a
   separate ledger. **Needs explicit user approval.**
3. **Score:**
   - SR/CR agreement with human on lines both call a reflection (baseline 59%, majority 66%);
   - then substitute the judge's labels into B's instances, re-apply counting rules and re-score
     with `score_lines.py`.
   - That gives a simulated "B + judge" micro-F1 and the CR→SR / SR→CR buckets, at no extra cost.
4. **Decide on the tuning sessions; report held-out.** Guard: SR→CR errors must not rise more
   than CR→SR falls; held-out agreement must not drop.
5. **If it helps:** implement the step, tests, rebaseline, then propose B + judge as the 3rd full run.

## Risks
- Fitting to the CASAA coders' generous CR use and moving away from the manual's default. The
  checklist and the default rule are the guard. Report SR→CR errors separately.
- Extra latency and cost per session: one short call.
- Without a human ceiling, a "low" agreement may still be near what coders reach.

## Outcome (2026-11-30)
Offline, on the 12 `casaa-miti-practice` sessions (Claude Sonnet 5.5, single runs, line level):
| | P | R | F1 | CR→SR | SR→CR |
|---|---|---|---|---|---|
| main (engine-v4) | 0.654 | 0.635 | 0.644 | 40 | 4 |
| main + judge | 0.703 | 0.684 | 0.693 | 13 | 13 |
F1 +0.049 (session bootstrap 95% CI +0.020 to +0.081); 7 sessions better, 0 worse. The branch
with the manual-faithfulness prompt edits plus the judge scored 0.683 (no gain over main + judge).

Implemented as `llm.judge_reflections` (engine-v5): one call per run, after `llm.code_batches`,
before `segment.split_on_reflection`; rules in `protocols/miti-4.2.1/instructions/reflection_rules.md`.

## What ships vs what was measured
- The shipped rules match the measured judge: the manual's four complex-reflection markers (p. 21),
  the sr default when undecided (p. 22), the "intense client emotions" sr note (pp. 20-21) and the
  manual's four SR/CR example sets (pp. 21-22), with two client turns before each reflection.
- Tried and dropped (2026-11-30, one judge-only pass on the same saved reflections): six client
  turns before plus a manual quote that plain summaries are simple. F1 0.665 vs 0.693 for the
  measured judge (CR read as SR rose 13 -> 25), so neither ships. The two changes were made
  together, so their separate effects are unknown.
- Small remaining difference: the measured script looked back four turns for the two client turns;
  the step takes the last two client turns before the reflection.
- Not yet measured end to end inside a full pipeline run; run fresh evals after deploy.
