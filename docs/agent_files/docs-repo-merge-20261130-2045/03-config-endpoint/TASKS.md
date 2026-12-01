---
status: draft
summary: Six tasks - single-source config in onolys/infra, ENDPOINTS in core, backend endpoint field, web selector, agent-run live data steps, final verification.
date: 2026-12-01
---
# Tasks: 03 Config single source + eval endpoint
Source of truth: docs/agent_files/docs-repo-merge-20261130-2045/03-config-endpoint/PRD.md. Layout from 01 (`onolys/`, `eval/`) is assumed. Eval keeps only report YAMLs and dataset data; models, routes, stt, prices live once in `onolys/infra` and are COPYed into the eval image. Workflows and the catalog 503 fix / errors banner belong to 04; rule text to 05; common removal to 02.

Shared areas: 02 touches `eval/web` build config (package.json, vite/tsconfig); Task 4 edits `eval/web/src` files only, so sequence after 02 or rebase. 04 owns the eval deploy trigger paths (the four `onolys/infra` files) and the first eval deploy that Task 5 must run with.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Single-source config in `onolys/infra` | 01 | done |
| 2 | `ENDPOINTS` in eval core, manifests, report check | 01 | done |
| 3 | Backend endpoint field, filters, index | 2 | done |
| 4 | Web endpoint selector | 3 | done |
| 5 | Live data steps (backfill, index, manifests) | 3; executed by 04 Task 9 (pre-merge, from the branch, before the first merged eval deploy) | deferred (live; runbook 04 cutover-runbook.md step 0) |
| 6 | Final verification | 1, 3, 4, 5 | deferred (after T5) |

## Task 1 — Single-source config in onolys/infra
What it is / what it means: Models, staging routes, stt providers and prices exist once, under `onolys/infra` (PRD R1, R2, Decisions 1, 2, 8). Eval reads them via image `COPY` and env paths.
What changes at a high level: Delete `eval/config/` and `eval/backend/prices.yaml`. Merge eval's extra routes entries (`miti_code`, `miti_globals`, `tips`, `oneshot`, claude `oneshot` override, `test-broken-*`) into `onolys/infra/staging/routes.yaml`. Add `onolys/infra/prices.yaml`; `costs.py` reads `PRICES_FILE`; drop the pyproject package-data entry. Eval Dockerfile copies the four files. `check_config.sh` checks the four files. Test helpers use one constant and set `MODELS_FILE`, `ROUTES_FILE`, `PRICES_FILE`. Add a test that routes presets only use `litellm_id`s present in `models.yaml`.
Done when: `eval/config/` and `eval/backend/prices.yaml` are absent. Eval backend pytest and product route-schema tests on the merged staging routes pass. `check_config.sh` passes. A structural test confirms the Dockerfile copies the four files.

## Task 2 — ENDPOINTS in eval core
What it is / what it means: One list of endpoints (`miti` only), tied by tests to engine evaluation folders and report files (PRD R3, Decision 3).
What changes at a high level: `core/constants.py` gets `ENDPOINTS = {"miti": EVALUATION_IDS}` and `Endpoint = Literal["miti"]`. `reports.py` requires the report stem to be an `ENDPOINTS` key and its `evaluations:` to equal that list (replacing the ad hoc claimed-once loop). Each of the 9 dataset manifests gains `endpoint: miti`; `DatasetMetadata` gains `endpoint`. Write tests first.
Done when: Core tests: every evaluation in exactly one endpoint; `EVALUATION_IDS == set(Engine.evaluations())`; every manifest carries `endpoint`. Reports test: stem and `evaluations` match `ENDPOINTS`. `uv run --package onolys-eval pytest eval/core/tests` and the reports tests pass.

## Task 3 — Backend endpoint field, filters, index
What it is / what it means: Every run carries a required `endpoint`, with no missing-endpoint read path (PRD R3, Decisions 4, 5).
What changes at a high level: `build_run_doc` sets `endpoint`; `SUMMARY_FIELDS` includes it. `POST /v1/runs` requires it; engines outside the endpoint give 422 `Invalid run selection`; rerun copies it. Optional `endpoint` query on `GET /v1/runs`, `/v1/options`, `/v1/datasets`; options gain `endpoints` and `EngineOption.endpoint`. Compare rejects mixed endpoints with 422. `firestore.indexes.json` (in `eval/`) adds composite `eval_runs (endpoint ASC, created_at DESC)`. Update `backend-api.md` rows.
Done when: Backend tests cover required endpoint, wrong pair 422, summary and rerun carry it, `?endpoint=` filters runs/options/datasets, mixed compare 422. Index file contains the composite. Grep finds no code path reading a run without `endpoint`.

## Task 4 — Web endpoint selector
What it is / what it means: Selector appears only once there are two endpoints; nothing visible changes today (PRD R4, Decision 7). Shares `eval/web` with 02.
What changes at a high level: `api.ts` gets `Endpoint`, `endpoint` on `RunSummary`/`RunInput`, and the query param on options/datasets/runs. `NewRun` and `Runs` render the selector only when `options.endpoints.length > 1`, scoping engines, datasets and history; state lives in `?endpoint=`. Requests always send `endpoint=miti`.
Done when: Vitest: no selector with one endpoint; with a two-endpoint fixture the selector scopes `NewRun` and `Runs`; requests send `endpoint`. `npm run typecheck` and `npm test` pass in `eval/web`.

## Task 5 — Live data steps (agent work)
What it is / what it means: Existing Firestore and bucket data must match the new code before the deployed eval serves it (PRD R5, Agent steps). Run by the agent with gcloud (`/root/google-cloud-sdk/bin/gcloud`), not the owner; the backfill script is not committed.
What changes at a high level: Executed by 04 Task 9 (pre-merge, from the branch, before the first merged eval deploy), not after a 04 deploy. In order: (1) backfill `eval_runs` with `endpoint="miti"` where absent, after checking the old `_Record` model tolerates the extra field; (2) deploy the composite index with explicit eval project, before the new backend serves `?endpoint=`; (3) re-upload dataset manifests (`eval upload <id>`); (4) delete any run still failing to load.
Done when: A query shows zero `eval_runs` without `endpoint`. Index state is READY. Bucket manifests all carry `endpoint`. The deployed `GET /v1/runs` returns no load errors. Results are recorded in the handoff.

## Task 6 — Final verification
What it is / what it means: Acceptance pass for the sub-project (PRD Acceptance Criteria).
What changes at a high level: No new code. Walk every criterion, including image contents equal to the `onolys/infra` files, and list gaps for 04 or 07 (docs wording).
Done when: Core, backend and web test runs from Tasks 1-4 are green. The no-endpoint grep is clean. Task 5 evidence is present. Any gap is listed as a follow-up.
