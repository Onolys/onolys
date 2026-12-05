---
status: draft
summary: 11 tasks to build the read-only cost report script (windows, categories, attribution, layers 1-7, scenarios, render, live sources, guards, CI wiring, docs)
date: 2026-12-04
---
# Tasks: Cost report script (SP01)
Source of truth: `docs/agent_files/feat-billing-analytics-flags-20261204-1801/01-cost-report/PRD.md`. Builds a local, read-only terminal script under `scripts/cost_report/` that prints seven stacked cost layers for prod, staging and eval. Pure logic is stdlib-only and tested offline; cloud I/O sits in thin adapters. Follow `docs/rules/coding-rules.md` and `docs/rules/infra-rules.md` (tests in `tests/`, run in CI not locally, jobs under 5 min).

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Scaffold, CLI args, UTC windows | none | done |
| 2 | CI wiring (path filter, case table, prod-guards step) | 1 | done |
| 3 | Config files and category mapping | 1 | done |
| 4 | Attribution and conservation | 3 | done |
| 5 | Layers 1-6, eval view, warnings | 3, 4 | done |
| 6 | Design estimate and scenario (layer 7) | 5 | done |
| 7 | Render: text tables and CSV | 5, 6 | done |
| 8 | Source adapters, credentials, `--doctor` | 1, 3 | done |
| 9 | End-to-end run, degradation paths, exit codes | 7, 8 | done |
| 10 | Static guards and config drift tests | 8, 9 | done |
| 11 | Docs and indexes | 9 | done |

## Task 1 — Scaffold, CLI args, UTC windows
What it is / what it means: The skeleton of the standalone PEP 723 script (not a workspace member, imports nothing from `onolys/` or `eval/`) plus window logic. Covers PRD Architecture, CLI, Windows, Decisions 1, 3, 4.
What changes at a high level: Create `scripts/cost_report/` with the thin `cost_report.py` entry (args to run) and `windows.py`. Arguments: `--env`, one of `--since/--day/--month`, `--csv`, `--scenario` (repeatable), `--net`, `--doctor`, `--billing-dataset`. Windows are UTC, snap to whole completed days (`Nh` rounds up, end = 00:00 UTC today), then clamp to billing coverage; the effective window and any clamp are exposed for printing first.
Done when: stdlib `unittest` cases in `scripts/cost_report/tests/` prove month edges, current-month month-to-date, `24h`/`36h` rounding, clamp to first and last billing day, and arg validation (one window flag only, default `--since 30d`).

## Task 2 — CI wiring
What it is / what it means: Make the new tests run in CI and route the script path to the `prod` flag. Covers PRD Tests/CI and Owns list; infra-rules 1-3.
What changes at a high level: Add `scripts/cost_report/**` to the `prod` flag in `.github/path-filters.yml`. Add a case to `scripts/ci/tests/path_filters_cases.json` (prod true, eval false, docs false). Add one step to `prod-guards` in `.github/workflows/prod-ci.yml` running `python3 -m unittest discover -s scripts/cost_report/tests` (no `uv sync`).
Done when: the path-filter test job passes with the new case, `prod-guards` runs the discover step green on the branch, and the job stays well under 5 minutes.

## Task 3 — Config files and category mapping
What it is / what it means: The three single-source config files and the service/SKU to category mapper. Covers PRD Categories, Config, Decision 5 and the DEFERRED mapping refinement (ship an initial version only).
What changes at a high level: Add `config.toml` (per env GCP project, billing dataset, Anthropic workspace ids, OpenAI project ids, admin-key secret ids), `categories.toml` (ordered regex, first match; `llm`, `stt`, `voice`, fixed `compute`, `storage`, `database`, `logging`, `other`) and `design.toml` (20 min audio, ~40k in/~4k out tokens, 10 min interview, fallback list prices, each with source and date). Add `categories.py`; unmapped SKUs fall to `other`.
Done when: tests show every fixture row maps exactly once, totals are conserved across categories, unmapped rows land in `other`, and variable (llm+stt+voice) vs fixed split is correct.

## Task 4 — Attribution and conservation
What it is / what it means: Spread billed variable dollars onto sessions so attributed always equals billed. Covers PRD Attribution table, Decisions 6, 7, 12.
What changes at a high level: Add `attribution.py`: LLM pool weighted by run cost (unpriced runs by `input + 5*output` tokens scaled to priced runs), STT pool by recording duration, voice pool by interview duration landing on the interview's session or an orphan bucket. One scale factor per env per pool, returned for printing. Failed and retried runs stay in totals with their own count and dollars; an interview and its session count once.
Done when: tests prove sums equal billed to the cent, zero usage, unpriced runs, failed runs on their own line under both denominators, interview+session counted once, interview own count/minutes/$, orphan interview, and STT with no recordings.

## Task 5 — Layers 1-6, eval view, warnings
What it is / what it means: The plain-data builders for layers 1-6 so each aggregate exists before what depends on it, plus the eval view. Covers PRD Layers 1-6, Eval view, Warnings, Privacy, Decisions 5, 6, 8, 12.
What changes at a high level: Add `layers.py` with `run(sources, cfg, window)` taking injected source callables (no Google or httpx imports). Builds usage counts, raw bill (gross, credits, net, `--net`), unit costs with scale factors, per-completed and per-attempted session averages, per-active-user averages (window and monthly-normalized), fixed infra. Eval env gets layers 1-3 plus $ per eval run, per model, per transcript, with the Firestore estimate beside the bill as a ratio (no scaling). Warnings: `other` over 2%, provider vs Firestore over 10x, active users under 5, windows under 28 days, Pacific day-boundary note.
Done when: tests on fixtures prove layer math, interviews in every layer, per-user monthly normalization, eval ratio without scaling, and each warning trigger.

## Task 6 — Design estimate and scenario (layer 7)
What it is / what it means: The estimate-vs-measured comparison and scenario calculator. Covers PRD Layer 7, `--scenario`, Decisions 12, 13.
What changes at a high level: Add `scenario.py`: design estimate from `design.toml` printed beside measured numbers; scenario rows (cost, price at margin, worst case at `SESSION_CAP_DAY` x `AI_CAP_DAY`). `interviews` is a separate input with its own minutes and $, counted inside `sessions`; optional `audio_min=`, `interview_min=`. `interviews > sessions` is an error.
Done when: tests cover `users=50,sessions=20,interviews=10,margin=70`, worst case at caps, interviews as separate input, and `interviews > sessions` rejected.

## Task 7 — Render: text tables and CSV
What it is / what it means: Turn layer data into the terminal output and optional CSV. Covers PRD TL;DR, Privacy, CSV.
What changes at a high level: Add `render.py`: window and clamp first, layers in fixed order per env, reconciliation line (attributed equals billed), printed warnings and notes, the "n=N: averages are near-individual, do not share" line. Long-format CSV, one row per label. No uid, email, session id or free text anywhere.
Done when: tests assert layer order, the reconciliation line, CSV rows are unique per label, and neither text nor CSV contains uids or session ids.

## Task 8 — Source adapters, credentials, `--doctor`
What it is / what it means: The thin I/O layer returning plain dicts; heavy imports only inside these functions. Covers PRD Data flow, Firestore reads, Credentials, `--doctor`, Decisions 2, 9, 10.
What changes at a high level: Add `sources/billing.py` (BigQuery; table discovered by `gcp_billing_export_v1_*`, filtered by `project.id`, `--billing-dataset` override, `usage_start_time` in UTC), `sources/providers.py` (Anthropic and OpenAI cost/usage APIs, one paged-GET helper, group by workspace/project, unmapped shown as `unassigned`), `sources/usage.py` and `sources/eval_usage.py` (Firestore with field selection, no new indexes). Admin keys from env vars, else Secret Manager in project `onolys`. `--doctor` checks each source and lists Anthropic workspaces and OpenAI projects. Verify API response shapes and units against vendor docs while implementing.
Done when: tests parse recorded sample provider JSON bodies (units, grouping, daily buckets), and field-selection lists exclude transcripts, titles, goals and report text. Live behavior is checked by the owner via `--doctor`.

## Task 9 — End-to-end run, degradation paths, exit codes
What it is / what it means: Wire sources, layers and render into the real entry point and handle failures. Covers PRD Degradation, Acceptance Criteria.
What changes at a high level: `cost_report.py` resolves the window, calls adapters per env, runs layers, renders. Missing admin key: provider skipped with a note and flagged in layers 2-7. Empty or missing billing table: notice, layer 1 still printed, layers 2-7 skipped for that env, exit code 3. Unmapped workspace and unmapped SKUs print explicit notes.
Done when: injected-source tests prove missing-key, empty-table (exit 3), unmapped workspace and unmapped SKU paths, `--env all`, and `--net`; the module imports without Google or httpx installed.

## Task 10 — Static guards and config drift tests
What it is / what it means: Tests that keep the script read-only and its config honest. Covers PRD Read-only, Config drift, Tests list, Decision 13.
What changes at a high level: A static test scans script and test sources for write calls and DML SQL and fails on any. A drift test reads `utils/config.py` via `ast` and fails if `design.toml` caps differ from the `onolys_api` defaults (10 / 5). A second test checks the env projects in `config.toml` against `onolys/infra/*/terraform.tfvars`.
Done when: the guard tests pass in the `prod-guards` job, and each fails when a write call or a drifted value is injected in a throwaway fixture.

## Task 11 — Docs and indexes
What it is / what it means: Document the method and update indexes. Covers PRD Owns list, Decision 11, docs acceptance criterion.
What changes at a high level: Add `docs/onolys/reference/cost-report.md` (method, flags, config, layers, attribution) and a usage-only `scripts/cost_report/README.md`. Add one row each in `scripts/README.md`, `docs/README.md`, `docs/onolys/reference/README.md`. Add a secrets note in `docs/onolys/reference/infra.md` (admin keys are manual, not Terraform). Follow `docs/rules/docs-rules.md`.
Done when: the docs link check passes and every new doc is linked from its index.

## Owner steps
From PRD Manual steps (not tasks; owner handles later):
1. Create the Anthropic Admin key (and OpenAI admin key if used); store as `anthropic-admin-api-key`, `openai-admin-api-key` in project `onolys`. [done 2026-12-04: both keys version 1 enabled; `--doctor` key ok for both]
2. Grant own account BigQuery Data Viewer + Job User on the three billing datasets' projects, Firestore viewer on all three, Secret Manager accessor on the two secrets. [done in effect: live `--doctor` and prod run read all sources]
3. After export tables appear (about a day), run `--doctor`; copy workspace/project ids into `config.toml`. [done: Anthropic workspaces and OpenAI projects filled; OpenAI "Default project" left unmapped ($176.44 in last 7d shows as `unassigned`)]
4. Confirm export type is Standard usage cost (table `gcp_billing_export_v1_<ID>`). [done: owner confirmed 2026-12-04]
5. After a few sessions and interviews, share real export rows (Speech-to-Text, Vertex Gemini Live, Gemini API SKUs) so `categories.toml` can be refined.
