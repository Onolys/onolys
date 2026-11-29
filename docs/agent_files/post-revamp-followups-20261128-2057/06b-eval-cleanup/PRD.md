---
status: draft
summary: Eval-side PR 6 - eval owns and refreshes its docs (new backend-api.md), drop the redundant EVAL_ prefix from settings and GitHub vars, deploy-owned git_sha out of committed tfvars, seed test data through create_run + tick + cell worker, import MAX_CHANGE_GOAL_CHARS and BlobStore.read_range from onolys.
date: 2026-11-29
---
# PRD: 06b Eval cleanup

Repo/branch: Onolys/onolys-eval (`chore/eval-cleanup`, off main after SP04 and 06a merged) · Depends on: 06a (onolys main carries `BlobStore.read_range`, `onolys_engine.MAX_CHANGE_GOAL_CHARS`, 06a's engine entry), 04 (pin convention, docs describe SP03/04 state), 03 (per-combo run model) · Owns: `docs/**` (eval), `AGENTS.md`, `backend/src/onolys_eval_backend/{config.py,allowlist.py,constants.py,storage.py,uploads/{audio,direct}.py,runs/models.py}`, `backend/tests/**` (seeding helpers, renames), `.github/workflows/{deploy-eval,_deploy-cloudrun}.yml`, `scripts/ci/release_target.py`, `infra/**`, `pyproject.toml`+`uv.lock` pin. Not owned: onolys repo (06a), run model/compare/report content (SP02-04), `docs/rules/core-rules.md` (SP01 copies it into eval; only verified here).

## TL;DR
Five leftovers. (1) Eval docs become current and eval-owned, incl. a new `backend-api.md`. (2) `EVAL_*` prefix dropped (settings and GitHub vars; one env, prefix is noise). (3) Eval infra keeps its IAM model, `git_sha` leaves committed tfvars (auto-filled from live), `staging` remnants renamed where free, kept where the product forces it. (4) Compare/scheduler test data is seeded through `create_run` -> `run_tick` -> `CellWorker.execute`, not hand-built group docs. (5) Own `MAX_CHANGE_GOAL_CHARS` and `read_head` GCS-client reach-in deleted; use onolys exports.

## Problem
| # | Gap | Evidence |
|---|---|---|
| 1 | `eval-site.md` stale: `eval/web`, `eval/backend`, "production run pipeline", `/v1/options` presets, "Legacy runs", engine+selection run body, rerun "with engines, selection"; API table lacks delete and (post-SP03/04) compare/changelog routes | [verified: `docs/reference/eval-site.md` lines on Legacy runs, API table; real routes `grep @router` -> `read_runs.py`, `eval_delete.py:66 POST /v1/runs/{id}/delete`, `runs/routes.py`] |
| 1b | `eval-datasets.md:3` says `eval/datasets/<id>/`; `isolated-environments.md:19` documents `ENV=staging`/`config/staging/` and `EVAL_MAX_PER_PROVIDER`; no `backend-api.md` (onolys copy is 26 lines, auth only) | [verified: files; `AGENTS.md:7` links only 3 docs] |
| 2 | `EVAL_*` everywhere in an eval-only repo | [verified: `grep EVAL_` -> `config.py:25,45-54`, `allowlist.py:4`, `deploy-eval.yml:20-21,72-78,83-84,116,169-171,189-190,223-225,238-239,259-260`, `release_target.py:15-33`, `services.tf:30,76,182`, `seed-secrets.py:8,68-72,117`, `outputs.tf:74`, tests, docs] |
| 3 | `git_sha` hand-pinned in committed tfvars (stale-prone) | [verified: `infra/isolated-environment/environment-eval.tfvars:13-14`; `services.tf:2-5`] |
| 3b | `runtime_env = "staging"`, dir `config/staging/`, Dockerfile `ENV=staging`, `staging` in comments/docstrings, test bucket `onolys-eval-data-staging` | [verified: `services.tf:7-8`, `backend/Dockerfile:30`, `__init__.py:1`, `pyproject.toml` description, `isolation.tftest.hcl:47-50`] |
| 4 | Test data built by hand: `repository.create_group` + `update_run` with computed counters, `create_cell`/`claim_cell`/`finish_cell` loop, `pack` of reports | [verified: `helpers/compare_seed.py:145-205`, `helpers/scheduler.py:group()`]; review flagged "seeding via admit_cell" [verified: `docs/agent_files/feat-eval-phase-4-.../review-2026-11-29-1900.md:25`] |
| 5 | `MAX_CHANGE_GOAL_CHARS = 4000` own copy; `Bucket.read_head` reaches `GcsBlobStore.client.bucket().blob()` | [verified: `constants.py:40` (users `uploads/direct.py:21,80`, `uploads/audio.py:14,54`, `runs/models.py:8,60`); `storage.py:33-41`, caller `uploads/audio.py:131`, tests `test_persistence.py:106-110`, `test_upload_concurrency.py:161-167`] |

## Goals / Non-Goals
**Goals:** items 1-5 closed with no behaviour change except renamed env names. **Non-Goals:** IAM model change (WIF trust stays repo + `refs/heads/main`, same call as 06a decision 3); renaming secret ids (`eval-allowed-emails-eval`, destroy/create); `VITE_EVAL_API_URL` / `__EVAL_BACKEND_ORIGIN__` (they name "the eval API", not a prefix); new infra design; core-rules copy (SP01).

## Requirements
**R1 Docs (write last, from code on the merged tree).** Rewrite `docs/reference/eval-site.md` as the site/user guide for the post-SP02/03/04 state: per-combo runs, runs page (select <=4, Open/Re-run/Cancel/Delete, duplicate guard), launch (engines x models/tiers/efforts, `/v1/options` = engines/models/tiers/efforts + defaults, no presets), compare tabs from report YAML, Global view, line table, changelog popup, cost note; delete Legacy runs paragraph, "production run pipeline" claim (cells run through `CellWorker` with the pinned engine), `eval/*` paths, run-body example (engines+selection kept only if SP03 kept them). Move the HTTP table out to **new `docs/reference/backend-api.md`**: auth/allowlist error table (from the onolys copy in git history), settings table (R2 names), full route table generated from code at writing time (incl. `POST /v1/runs/{id}/delete`, `/v1/compare/*`, `/v1/engine/changelog`, `/tasks/*` OIDC-only, `/healthz`). Refresh `eval-datasets.md` (`datasets/<id>/` path, converters list vs `core/src/onolys_eval/*.py`) and `isolated-environments.md` (R2/R3 names, `ENV`, config dir, `git_sha`, rollout section kept only if still true). `AGENTS.md` lists all four + `core-rules.md` (verify present from SP01; add pointer if missing).
**R2 Rename.** Target = drop `EVAL_`:
| Old | New |
|---|---|
| `EVAL_ALLOWED_EMAILS`, `EVAL_MAX_PER_PROVIDER`, `EVAL_INTERNAL_RETRIES`, `EVAL_CELL_TIMEOUT_S`, `EVAL_ROUTER_ALLOWED_FAILS`, `EVAL_ROUTER_COOLDOWN_S` (app env; last four missing from the brainstorm list but same rule) | `ALLOWED_EMAILS`, `MAX_PER_PROVIDER`, `INTERNAL_RETRIES`, `CELL_TIMEOUT_S`, `ROUTER_ALLOWED_FAILS`, `ROUTER_COOLDOWN_S` |
| GitHub vars `EVAL_GCP_PROJECT`, `EVAL_WIF_PROVIDER`, `EVAL_DEPLOYER_SA`, `EVAL_HOSTING_SITE`, `EVAL_VITE_FIREBASE_{API_KEY,AUTH_DOMAIN,APP_ID}` | `GCP_PROJECT`, `WIF_PROVIDER`, `DEPLOYER_SA`, `HOSTING_SITE`, `VITE_FIREBASE_{API_KEY,AUTH_DOMAIN,APP_ID}` (same name the web build already uses) |
| operator env for `seed-secrets.py` | `ALLOWED_EMAILS` |
Edit `config.py` aliases, `allowlist.py` docstring, `services.tf` env names (secret ids unchanged), module `variables.tf` description, `outputs.tf:74`, `seed-secrets.py` + test, `deploy-eval.yml` (job env, required-env check at `:116`, `vars.*`), `_deploy-cloudrun.yml` header, `release_target.py` (reads bare names; messages), all tests/docs. Hard rename, no fallback aliases in code (rule 16).
**R3 Infra.** (a) WIF: no change to provider/IAM; var names per R2 (06a's `<ENV>_*` exists to tell prod from staging in one repo; eval has one env). (b) `git_sha`: owner = deploy-eval (unchanged). Remove `git_sha` from `environment-eval.tfvars`; add `infra/scripts/live-tfvars.py` (hand copy of 06a's script, project/services fixed to eval: reads `GIT_SHA` of `onolys-eval-backend-eval` via Cloud Run API + ADC, writes git-ignored `infra/isolated-environment/live.tfvars`) with a fixture-JSON parse test; README plan/apply command runs it first. `llm_secrets` is a Secret Manager id map (Terraform-owned config, not CI-set) -> nothing to change; stated in README. (c) `staging`: Cloud Run `ENV=staging` stays - `onolys_api` accepts only local/test/staging/prod and treats `staging` as the deployed non-prod mode [verified: `api/.../config.py` `ENVS`, `:165,174`]; comment in `services.tf` and `isolated-environments.md` says so. Free renames only: local var `runtime_env` -> `product_env`, `staging` wording in `routes.yaml` comments, `backend/pyproject.toml` description, `__init__.py` docstring, tftest bucket string -> `onolys-eval-data-external`. The `config/staging/` directory is NOT renamed here (see Open Questions: rename needs a two-phase image/env cutover).
**R4 Seed via real path.** Replace `helpers/compare_seed.py:seed` and `helpers/scheduler.py:group` internals: `ensure_session` as today (it is the application's import path), then `runs.create.create_run` (one run doc per combo, SP03 shape) -> `run_tick` until quiescent -> `CellWorker.execute` per queued cell with a scripted `engine_loader` returning the scenario's recorded report/usage or raising the recorded error code. Retries via the real retry path; cancelled scenarios via `cancel_run` + tick (pre-admission cancelled cells then have no doc, matching the fixtures' own comment). Delete direct `create_group`/`update_run`/`create_cell`/`claim_cell`/`finish_cell`/`pack` use and hand-computed counters; `repository.create_cell` (test-only per review) becomes private or is removed. Dataset blobs still written with `services.datasets.write_json` (that is the dataset store's input, not eval state). Clock: pass `CellWorker(clock=...)` and the recovery clock seam; `elapsed_s` uses `monotonic()` so snapshots must not include it (normalise in `snapshots.py`).
**R5 Imports.** Bump pin (both deps, `uv lock`) to the 06a merge commit or later (carries 06a's engine entry and `read_range`). `constants.py` drops `MAX_CHANGE_GOAL_CHARS`; importers use `from onolys_engine import MAX_CHANGE_GOAL_CHARS`. `Bucket.read_head` -> `Bucket.read_range(path, start, length)` = `self.blobs.read_range(path, start, length)`; `audio.py:131` calls `read_range(path, 0, 16)`; no `GcsBlobStore`/`google.api_core` import left in `storage.py`; tests renamed.

## Architecture
```
test seed:  scenario.json -> ensure_session -> create_run (N run docs) -> run_tick -> queue -> CellWorker.execute(scripted engine) -> Firestore
infra:      deploy-eval sets GIT_SHA -> live-tfvars.py (ADC, Cloud Run API) -> live.tfvars (ignored) -> terraform plan
imports:    onolys_engine.MAX_CHANGE_GOAL_CHARS ; onolys_api.data.blobs.BlobStore.read_range(key, start, length)
```

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Prefix | Drop `EVAL_` for app settings and GitHub vars | Keep for GitHub vars; adopt 06a `<ENV>_` | Single-env, eval-only repo; bare names match the web build's `VITE_*` and `GCP_REGION` already unprefixed |
| 2 | Secret ids | Keep `eval-allowed-emails-*` | Rename | Rename = destroy/create of a seeded secret; id is not a prefix problem |
| 3 | `ENV` value | Keep `staging` | New env value | Needs product `ENVS` change (not in 06a); document why |
| 4 | Config dir | Keep `config/staging/` | `config/eval/` | Image path and Terraform `ROUTES_FILE` must change together; a new-only image or env breaks the live revision, a dual-path image is compat code (rule 16). Cosmetic gain not worth it |
| 5 | git_sha | Deploy-owned, auto-filled live.tfvars | `ignore_changes`; keep committed value | Same reasoning as 06a decision 4; committed value goes stale on every deploy |
| 6 | live-tfvars sharing | Hand copy | Import from onolys / shared package | Cross-repo script, ~40 lines; same "hand-synced" convention as `config/models.yaml` |
| 7 | Seeding | Real create_run/tick/worker with scripted engine | Keep direct writes, relabel; real engine with stub LLM | Direct writes drift from the app's own state machine; a scripted engine keeps fixtures deterministic and free |
| 8 | Docs split | `eval-site.md` = user guide, `backend-api.md` = auth + settings + routes | One file | HTTP/env reference changes with code; user guide with UI |

## Manual steps (owner-only)
None required. Agent runs `gh variable set/delete` (cloud access available) and the Terraform plan/apply per the revamp rule.

## Rollout order (agent)
1. `gh variable set` the 8 new names (old kept). 2. Terraform: apply with BOTH old and new app env names on both Cloud Run services (infra-only transition; the running image still reads `EVAL_*`, and a new-only revision would fail startup so the apply would fail). 3. Merge the code PR (new names; deploy-eval's required-env check sees them) and let deploy-eval go green. 4. Terraform: drop the old env names; plan empty. 5. `gh variable delete` the 8 old names.

## Risks / Open Questions
- [OPEN] Seeding fidelity: scripted engine returns fixture "minimal subset" reports, not schema-valid ones; if the worker validates against `output_schema()`, the loader must return a permissive schema. Default: scripted engine exposes `output_schema()` = the fixture subset model; check at coding time, fall back to relaxing only the test double.
- [OPEN] Tick count to reach `partial`/`running` scenarios (`running.json`) with real queue stubs. Default: drive tick N times then stop the queue consumer; if a scenario cannot be reached through the real path, keep that single one hand-written and list it in the README.
- [OPEN] Pin target. Default: 06a merge sha or main tip at coding time (extra engine entries are harmless).
- [RESOLVED: SP01] core-rules.md copy; this SP only verifies.
- [RESOLVED: no change] `llm_secrets` ownership (secret-id map, not a CI value).
- [OPEN] Rename `config/staging/` -> `config/eval/`? Default: no (see Decisions 4). If wanted: two PRs (image carries both dirs + env pointing at new, then delete old).
- [DEFERRED] `Bucket` wrapper removal (rule 17); out of scope, wrapper stays thin.
- Risk: step 2 vs 4 ordering above; a new-only apply breaks the live revision. Mitigation: dual-name transition, plan gate before each apply.
- Risk: docs drift again. Mitigation: one test asserts every `app.routes` path appears in `backend-api.md`.

## Acceptance Criteria
1. `grep -rn "EVAL_" . --exclude-dir=agent_files --exclude-dir=node_modules` returns only `VITE_EVAL_API_URL`, `__EVAL_BACKEND_ORIGIN__`; `gh variable list` shows only the new names; deploy-eval green on main; Terraform plans empty after step 4.
2. `ALLOWED_EMAILS=" "` and `MAX_PER_PROVIDER=0` still raise in `test_config.py`/`test_auth.py` (renamed tests pass).
3. `staging` remains only in `ENV=staging` (documented why) and the `config/staging/` path; no `runtime_env`, no `onolys-eval-data-staging`.
4. `infra/scripts/live-tfvars.py` test passes; `environment-eval.tfvars` has no `git_sha`; `terraform plan` after a deploy shows no `GIT_SHA` diff.
5. `grep -rn "create_group\|update_run\|finish_cell\|claim_cell\|create_cell" backend/tests/helpers` is empty (or lists only the documented exception); compare goldens and `test_load.py` pass on the real-path seed.
6. `from onolys_engine import MAX_CHANGE_GOAL_CHARS` is the only definition (`grep -rn "MAX_CHANGE_GOAL_CHARS =" backend core` empty); `grep -rn "google.api_core\|\.client\.bucket" backend/src` empty; `Bucket.read_range` test: head 16 bytes, past EOF, missing key -> `BlobNotFoundError`.
7. Docs: `grep -n "eval/web\|eval/backend\|Legacy\|production run pipeline\|presets" docs/reference docs/implementation` empty; `backend-api.md` exists; route-coverage test passes; `AGENTS.md` links all four docs and `core-rules.md`; no dead relative links in `docs/`.
