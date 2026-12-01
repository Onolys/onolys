---
status: approved
summary: Eval measures Onolys MITI coding against human-coded reference sessions and compares engines, versions and model combos.
date: 2026-12-01
---

Approval: auto-approved under owner auto mode 2026-12-01 (gate G1 default); owner to review.

## Objective

1. Measure how closely the Onolys engine's MITI coding matches human coders, on private reference datasets and private uploads (transcript or recording, human labels optional).
2. References: CASAA MITI 4.2.1 / MITI 4 coded transcripts (full counts + 4 globals); AnnoMI, AnnoSUM-MI, AutoMISC, MI-TAGS sample, Welivita labels mapped to partial MITI counts/globals; HLQC (high/low quality only) and PHAC (no labels) are transcript-only inputs.
3. A run = sessions x engine evaluation (`miti` prod, `oneshot-single`, `oneshot-split`, `miti-parts`, `miti-jev`) x model combo (model/tier/effort from `onolys/infra/models.yaml`) x repeats.
4. Per session (equal weight): count error vs human counts, globals exact match, global ratings, summary scores recomputed from counts/globals, level agreement.
5. Per line (line evaluations only): line accuracy, macro F1, per-code detail, confusion; per volley slot: slot accuracy and slot macro F1.
6. Reliability and ops: repeat agreement across repeats, failures, time, estimated cost, cost-vs-count-error frontier; human-vs-human baseline shown as not available (needs a second coder).
7. Compare up to four finished runs on the same session set: leaderboard, lowest-count-error verdict, drill-down to lines/rationales, engine release notes between versions.
8. Purpose: choose and track the engine/combo used in prod; internal and allowlisted, not a validation claim (mission non-goal).

## Basis

- docs/mission.md
- onolys/infra/models.yaml
- eval/core/src/onolys_eval/constants.py
- eval/core/src/onolys_eval/run.py, eval/core/src/onolys_eval/adapters.py
- eval/core/src/onolys_eval/metrics/ (report_metrics.py, lines.py, reliability.py, operations.py, agreement.py, registry.py)
- eval/backend/src/onolys_eval_backend/catalog.py, matrix.py, engine_changelog.py, uploads/, runs/sources.py
- eval/backend/src/onolys_eval_backend/reports/miti.yaml
- eval/datasets/*/manifest.yaml
- eval/web/README.md, eval/web/src/compare/
