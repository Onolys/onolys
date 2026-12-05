---
status: draft
summary: Eval gets a clinician-detection run kind on the existing launch/cell/History machinery; each cell calls Engine.detect_clinician on a role-blind transcript and is scored against the pinned clinician speaker; own detection report, no coding metrics touched
date: 2026-12-05
---
# PRD: Eval clinician-detection metric (SP08)

**Repo/branch:** onolys, `feat/clinician-detect-and-access-limits` (PR 8 of 8, Phase 4)
**Depends on:** SP07 (`Engine.detect_clinician`, merged first). Brief `../brainstorm.md` #6, #7, #30 locked.
**Owns:**
- Eval core: `eval/core/src/onolys_eval/metrics/detection.py` (new, registers `clinician_detection_accuracy`, `detection_cost`), `metrics/__init__.py`.
- Eval backend: `cell_worker.py`, `eval_cells.py`, `eval_group.py`, `runs/{create,routes,responses}.py`, `compare/*` (kind-aware loader), `reports.py` + `reports/detection.yaml` (new), `catalog.py` (`/v1/options`), `constants.py`; backend tests.
- Eval web: `new-run/NewRun.tsx` (kind choice), `compare/report/*` (reuse table chart), `history/History.tsx` (kind badge); `generated/schema.d.ts`.
- Docs: `docs/eval/{concepts/metrics,concepts/what-eval-measures,reference/eval-site,reference/backend-api}.md`.
- **Shared:** none with SP01-06; calls SP07's engine function only.

## TL;DR
Owner launches a **Detection** run from New run: pick a dataset, sessions and model combos (frontier chat models and Jev). Each cell runs `Engine.detect_clinician` on that session's transcript, never shown roles, and is marked correct when the picked speaker equals the pinned clinician. A separate **Clinician detection** report shows accuracy, per-item right/wrong and cost per combo. Coding runs and coding metrics are unchanged.

## Problem
Brief #2 makes auto-detect unconditional and says the owner removes it if it fails. Without a number per model, "fails" is a guess. Eval cannot reuse a coding run: the coding path feeds manifest roles in [verified: `cell_worker.py:159` `speaker_map={"subject": session.clinician_speaker}`].

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| `clinician_detection_accuracy` per combo, per-item correct/incorrect, cost | Changing coding runs or metrics (#30) |
| Same combo picker as coding: frontier models + Jev | Detection from audio (#7: datasets hold none) |
| Reuse launch, scheduler, retries, cost, History, Compare shell | A separate CLI/job runner or new storage |
| Docs under `docs/eval/` | Prompt-variant matrix (real labels vs A/B), calibration plots |

## Requirements
**R1 Run kind.** `POST /v1/runs` gains `task: "coding" | "clinician_detection"` (default `coding`). Detection runs take dataset sessions + selection like coding but no `engines`; the one "engine" is detection. One run = one combo, one unit = session x repeat, exactly as today [verified: `matrix.plan_units`, one run per engine x combo]. `MAX_UNITS` still applies. Upload-backed sessions are allowed (they carry `clinician_speaker`) but the picker defaults to datasets.
**R2 Cell execution.** In `CellWorker.execute`, a detection cell skips `engine.run` and calls `Engine.detect_clinician(turns, llm=self._llm(cell), model=cell.route_snapshot.alias, metrics=metrics, deadline=...)` with the transcript from `read_transcript`. The existing `_llm` binds any route incl. Jev [verified: `cell_worker.py` `_llm` builds a router deployment from the pinned `route_snapshot`; Jev is a `classifier` model kind]. The call goes through `llm.decide` choices clinician/client, so one code path serves chat models and Jev.
**R3 Role-blind.** `detect_clinician` receives turns and shows only neutral A/B aliases (SP07 R2), so the prompt never contains `role` or real labels. Eval passes `turns` as stored; no extra stripping layer. Test asserts the rendered prompt has neither `clinician_labels` values nor role fields.
**R4 Gold.** Correct iff `detection.speaker == session.clinician_speaker`. The pinned session already holds that speaker, derived from the manifest `clinician_labels` roles at conversion [verified: `SessionManifest.clinician_labels: list[Nonempty]` min 1, unique; `eval_sessions.py:159` `inferred_clinician_speaker`; `EvalSession.clinician_speaker: str`]. No new manifest field, no re-publish.
**R5 Cell output.** Stored in the existing cell `report` blob (schema `detection.v1`): `{predicted, expected, correct, first_speaker_is, probabilities, model}`. Cost/usage reuse `cell.usage`, `usage_cost_usd`, `run_info.metrics`. Failed cells follow existing `failed` handling and are n/a, not wrong.
**R6 Metrics** (registered in core with the existing `@metric` contract, `better="higher"`/`"lower"`):

| Metric | Computation |
|---|---|
| `clinician_detection_accuracy` | Per session, share of repeats correct; mean over sessions (equal weight, like count error). `n`/`of` = sessions scored / selected. |
| `detection_item` | Per session x combo: correct count out of repeats (the right/wrong grid). |
| `detection_cost` | USD per session and total, from saved usage; `na` if unpriced (existing `usage_unpriced`). |

**R7 Report.** New `reports/detection.yaml` with tab **Clinician detection**: leaderboard section (table.ranked: accuracy, cost, failures) and per-session section (`heatmap.grid` rows item, cols combo). `load_reports` currently rejects any file except `miti.yaml` [verified: `reports.py`], so it is generalised to one file per run kind; coding reports stay unchanged.
**R8 Compare.** Detection runs compare only with detection runs on the same session set (existing pairing checks apply); mixing kinds returns the existing incompatibility error. Up to four runs, as today.
**R9 Web.** New run: a **Task** toggle (Coding / Clinician detection); detection hides engines and tips/line options and shows models/tiers/efforts and runs per cell. Compare renders the detection report with the existing table/heatmap charts; no coding tabs appear. History shows a kind badge.
**R10 Docs.** Metric definitions in `concepts/metrics.md`; scope in `what-eval-measures.md`; launch steps in `reference/eval-site.md`; `task` field and detection output in `reference/backend-api.md`.

## Architecture
```
New run (task=clinician_detection) -> POST /v1/runs -> same run doc + cells (task on both)
cell -> read_transcript -> Engine.detect_clinician(turns, llm=route client, model=alias)
     -> report blob detection.v1 + usage      (eval Firestore cells + blob store, as coding)
Compare(run ids) -> loader by kind -> core metrics (detection.py) -> detection.yaml sections
```
Storage is the existing eval Firestore `eval_runs`/cells collections and blob store; no new collection. The Cloud Tasks/tick scheduler is untouched.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Trigger | New `task` on `POST /v1/runs` and New run | CLI-only script; new `/v1/detection` endpoints | Reuses combos, keys, retries, cost, History, cancel/delete; least new surface |
| 2 | Cell reuse | Branch inside `CellWorker.execute` | Fake "engine" folder `config/evaluations/clinician-detect` | `/v1/options` requires a coder model kind per evaluation [verified: `catalog.py` raises `ConfigError` on none]; a fake pipeline is a hack |
| 3 | Gold source | Pinned `session.clinician_speaker` (from `clinician_labels`) | Re-read manifest per cell | Already hashed into run identity; one source of truth |
| 4 | Metric unit | Session (repeats averaged) | Per repeat | Matches coding metrics' equal-session weight |
| 5 | Report location | Own `detection.yaml` | New tab in `miti.yaml` | Independent of coding; coding tabs never show detection |
| 6 | Prompt variants | Single prompt (A/B) | Matrix with real labels | Not trivial; SP07 [OPEN] noted, function stays reusable |
| 7 | Jev | Same `decide` path, `typesafe/jev-1.14.0/none` combo | Special classifier branch | SP07 R1 builds the call for both |

## Risks / Open Questions
- [OPEN] Jev route: does the existing Jev deployment accept an arbitrary prompt with choices clinician/client (brief #6 says yes, "verified by Claude")? Check with one real call before building the UI; this PRD did not call it.
- [OPEN] Cell/run docs: adding `task` to `EvalCell.engine: Literal[*Engine.evaluations()]` and the run identity/dup-check touches `eval_group.py`/`duplicate_runs`; exact shape to settle in tasks (default: `engine="clinician-detect"` as a reserved value outside `Engine.evaluations()`, `task` derived from it).
- [OPEN] Compare loader is coding-shaped (`compare/loader.py` verifies tips, gold lines); size of the kind-aware split not measured. Default: detection uses a thin separate loader.
- [OPEN] Dataset speaker naming: some datasets may have one name for both roles or role-only labels; sessions with fewer than 2 speakers are n/a (SP07 raises `InputError`).
- [OPEN] Several `clinician_labels` per session exist in the manifest; the pinned session keeps one speaker. Default: correct iff equals it.
- [DEFERRED] A/B vs real-label comparison; calibration from `probabilities`.
- [RESOLVED: eval ignores rare races; no concurrency handling beyond existing cell leases]
- Risk: dataset transcripts are cleaner than real diarized audio, so accuracy overstates prod. Mitigation: SP07's spot-check of `clinician_detection` on real sessions (brief risks).

## Acceptance Criteria
- Core tests: accuracy per session/repeat, n/of, equal session weight, failed cell -> n/a not wrong, unpriced cost n/a; registry ids unique.
- Backend tests: `task=clinician_detection` plans session x repeat units, one run per combo; worker with fixture `llm` stores `detection.v1`, correct/incorrect against `clinician_speaker`; prompt has no roles/labels; Jev-kind combo accepted, chat/Jev kind mismatch still 422; detection and coding runs cannot be compared; `detection.yaml` loads; coding reports and `miti.yaml` unchanged.
- Web tests: Task toggle hides engines; detection Compare shows leaderboard and per-session grid only; `schema.d.ts` regenerated; existing coding tests green.
- Docs updated; link check passes; no coding-run behavior diff (existing eval tests green).
- One real run on one dataset with one frontier model and Jev before sign-off (owner-visible numbers).
