---
status: draft
summary: 6 tasks - core detection metrics, run kind and planning, cell worker branch with Jev check, report and compare, web, docs and real-run sign-off
date: 2026-12-05
---
# Tasks: Eval clinician-detection metric (SP08)
Source of truth: 08-eval-detect-metric/PRD.md. Adds a `clinician_detection` run kind to the existing eval launch/cell/History machinery, scored against the pinned `clinician_speaker`. Requires SP07 merged. Coding runs and metrics unchanged. Tests first in every task.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Core detection metrics | - | todo |
| 2 | Run kind: `task` on `POST /v1/runs`, planning, options | - | todo |
| 3 | Cell worker detection branch + Jev check | 1, 2 | todo |
| 4 | Detection report and kind-aware compare | 1, 3 | todo |
| 5 | Web: Task toggle, Compare, History badge | 4 | todo |
| 6 | Docs, schema regen, real-run sign-off | 5 | todo |

## Task 1 — Core detection metrics
What it is / what it means: The numbers per combo (R6, decision 4).
What changes at a high level: New `eval/core/.../metrics/detection.py` registering `clinician_detection_accuracy` (per-session share of repeats correct, mean over sessions, `n`/`of`), `detection_item` (correct count out of repeats per session x combo) and `detection_cost` (USD per session and total from saved usage, `na` if unpriced). Register in `metrics/__init__.py` with `@metric` contract, `better` set.
Done when: core tests prove accuracy per session and repeat, `n`/`of`, equal session weight, failed cell is n/a not wrong, unpriced cost is n/a, and registry ids are unique.

## Task 2 — Run kind: `task` on `POST /v1/runs`, planning, options
What it is / what it means: Detection runs launch like coding runs (R1, decision 1, resolved dup-check note).
What changes at a high level: `POST /v1/runs` gains `task: "coding" | "clinician_detection"` (default coding); `engine="clinician-detect"` is a reserved value outside `Engine.evaluations()` and `task` derives from it. Detection takes sessions, selection and combos but no engines; one run = one combo, one unit = session x repeat, `MAX_UNITS` applies. Adjust `runs/{create,routes,responses}.py`, `eval_group.py`/`duplicate_runs` dup-check, `constants.py`, `catalog.py` (`/v1/options` exposes the task without needing a coder model per evaluation). Task stored on run doc and cells.
Done when: backend tests show detection plans session x repeat units, one run per combo, coding runs unchanged, chat/Jev kind mismatch still 422, Jev-kind combo accepted.

## Task 3 — Cell worker detection branch + Jev check
What it is / what it means: Each detection cell calls SP07's engine function, role-blind, and scores it (R2-R5, decisions 2, 3, 7).
What changes at a high level: In `CellWorker.execute`, a detection cell skips `engine.run`, reads the transcript via `read_transcript`, calls `Engine.detect_clinician(turns, llm=self._llm(cell), model=route_snapshot.alias, metrics, deadline)`. Correct iff `detection.speaker == session.clinician_speaker`. Store `detection.v1` `{predicted, expected, correct, first_speaker_is, probabilities, model}` in the cell report blob; usage/cost reuse existing fields; `InputError` (under 2 speakers) and failures are n/a via existing `failed` handling.
Done when: worker tests with fixture llm store `detection.v1` correct/incorrect against `clinician_speaker`; the rendered prompt has neither `clinician_labels` values nor role fields; under-2-speaker session is n/a. Before building the UI, one real call confirms Jev (`typesafe/jev-1.14.0/none`) accepts the prompt with choices clinician/client.

## Task 4 — Detection report and kind-aware compare
What it is / what it means: A separate Clinician detection report (R7, R8, decision 5).
What changes at a high level: New `reports/detection.yaml` (tab Clinician detection: `table.ranked` leaderboard with accuracy, cost, failures; `heatmap.grid` per-session item x combo). Generalise `load_reports` to one file per run kind; add a thin detection loader beside `compare/loader.py`. Compare is kind-aware: detection runs pair only with detection runs on the same session set, mixing kinds returns the existing incompatibility error; up to four runs.
Done when: backend tests show `detection.yaml` loads, coding reports and `miti.yaml` unchanged, detection and coding runs cannot be compared.

## Task 5 — Web: Task toggle, Compare, History badge
What it is / what it means: Owner can launch and read detection runs (R9).
What changes at a high level: `new-run/NewRun.tsx` Task toggle (Coding / Clinician detection); detection hides engines and tips/line options, shows models/tiers/efforts and runs per cell, datasets by default. `compare/report/*` renders the detection report via existing table and heatmap charts, no coding tabs. `history/History.tsx` kind badge. Regenerate `generated/schema.d.ts`.
Done when: web tests show the toggle hides engines, detection Compare shows only leaderboard and per-session grid, History shows the badge, and existing coding web tests are green.

## Task 6 — Docs, schema regen, real-run sign-off
What it is / what it means: Document the feature and confirm it works on real models (R10, acceptance).
What changes at a high level: Update `docs/eval/concepts/metrics.md`, `what-eval-measures.md`, `reference/eval-site.md` (launch steps), `reference/backend-api.md` (`task` field, `detection.v1`) per docs rules.
Done when: docs updated, link check passes, full eval tests show no coding-run behavior diff, and one real run on one dataset with one frontier model and Jev produces owner-visible numbers.

Owner-only: review the real-run numbers and decide whether to keep auto-detect (brief #2).
