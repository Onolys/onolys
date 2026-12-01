---
status: draft
summary: Six tasks - single-source config in onolys/infra, ENDPOINTS in core, backend endpoint field, web selector, completed live data work and deferred owner verification.
date: 2026-12-01
---
# Tasks: 03 Config single source + eval endpoint
Source of truth: docs/agent_files/docs-repo-merge-20261130-2045/03-config-endpoint/PRD.md. Layout from 01 (`onolys/`, `eval/`) is assumed. Eval keeps only report YAMLs and dataset data; models, routes, stt, prices live once in `onolys/infra` and are COPYed into the eval image. Workflows and the catalog 503 fix / errors banner belong to 04; rule text to 05; common removal to 02.

Shared areas: 02 touches `eval/web` build config (package.json, vite/tsconfig); Task 4 edits `eval/web/src` files only, so sequence after 02 or rebase. 04 owns the eval deploy trigger paths (the four `onolys/infra` files). The [cutover runbook](../04-ci-deploy/cutover-runbook.md) tracks the first eval deployment as an owner follow-up.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Single-source config in `onolys/infra` | 01 | done |
| 2 | `ENDPOINTS` in eval core, manifests, report check | 01 | done |
| 3 | Backend endpoint field, filters, index | 2 | done |
| 4 | Web endpoint selector | 3 | done |
| 5 | Live data steps (runs, indexes, manifests) | 3, D08 | done · [recorded evidence](../04-ci-deploy/cutover-evidence.md#a-old-eval-run-data-project-onolys-eval) |
| 6 | Final verification | 1, 3, 4, 5 | deferred (owner follow-up) |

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

## Task 5 — Live data steps
[D08](https://github.com/Onolys/onolys/pull/130) removed the endpoint field from runs and dataset manifests, and removed the endpoint composite index from the index configuration. The [cutover evidence](../04-ci-deploy/cutover-evidence.md) in [#154](https://github.com/Onolys/onolys/pull/154) records empty run collections, so there was nothing to backfill. Both replacement indexes were READY. Nine datasets were reconverted and uploaded, and readback of manifests and Gold had zero mismatches. The two retired datasets were removed.

## Task 6 — Final verification
The owner will review the applicable acceptance criteria against the current contract and CI, check that the eval image contains the expected `onolys/infra` files, and verify deployed `GET /v1/runs` after the first authorized eval deployment. Record any gaps alongside the Task 5 evidence or in the 04 or 07 tracker. This follow-up does not gate implementation.
