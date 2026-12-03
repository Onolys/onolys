---
status: in-progress
summary: 28 tasks across 5 sequential PRs (02a de-dup, 02b engine, 02c API, 02d web + tests location, 02e infra + new buckets + data wipe); semantic edits first, then pure moves
date: 2026-12-02
---

# Tasks: 02-restructure (Part 2 of repo restructure)

Source of truth: [PRD.md](PRD.md). Five PRs, one per phase (02a-02e), each branched from `main` after the previous phase merges (`chore/restructure-<phase>`). No `[OPEN]` items. Rules for every task: one move group = `git mv` plus all reference rewrites in one commit; no compat shims; grep-old-path gate returns 0 before push; local checks are ruff and typecheck only, tests run in CI. CI already exists, so no CI-wiring task. Agents never merge; owner merges each phase PR.

**02a status**. PR [#191](https://github.com/Onolys/onolys/pull/191) passed 39 checks and merged as `8e3eaf92`.

**02b status**. PR [#192](https://github.com/Onolys/onolys/pull/192) merged as `967cddb3`. The owner reported 39 passing checks, with the longest taking 3m 58s.

**02c status**. PR [#193](https://github.com/Onolys/onolys/pull/193) merged as `464d48db`. The owner reported 39 passing checks, with the longest taking 3m 43s.

**02d status**. PR [#194](https://github.com/Onolys/onolys/pull/194) merged as `1312dbfb`. The owner reported 39 passing checks, with the longest taking 3m 19s.

**02e status**. Tasks 22–25 are complete. Task 26 cutover code, static checks, and review are complete. Behavioral suites will run in the PR. Staging and eval smoke checks follow the owner's merge and the resulting deployments. Task 27 follows those smoke checks. Task 28 follows the owner's production release and a passing production smoke test.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | 02a: Engine constants, exports, bump (RQ1, RQ14, D2) | 01 merged | done |
| 2 | 02a: API and eval import the engine constants (RQ1) | 1 | done |
| 3 | 02a: Eval reads engine facts; `CodedSpan` swap; regen eval web types (RQ1, RQ2, D17) | 1, 2 | done |
| 4 | 02a: Rule R4 (RQ13) | 3 | done |
| 5 | 02b: Engine data moves to `config/` (RQ3) | 02a merged | done |
| 6 | 02b: Combo to AllowedPipeline rename (RQ17, D11) | 5 | done |
| 7 | 02b: Engine code moves to `implementation/` (RQ3, D3, D12) | 6 | done |
| 8 | 02b: YAML headers and loader docstrings (RQ4) | 7 | done |
| 9 | 02b: Protocol Pydantic model (RQ5, D9) | 7 | done |
| 10 | 02b: Prices validation (RQ5, D10) | 7 | done |
| 11 | 02b: Engine bump, changelog, `uv.lock`, rule R5 (RQ13, RQ14) | 8, 9, 10 | done |
| 12 | 02c: API `utils/` moves (RQ6, D16) | 02b merged | done |
| 13 | 02c: API `external/` moves (RQ6, D5, D7, D18) | 12 | done |
| 14 | 02c: API feature-folder splits (RQ6, D4, D6) | 13 | done |
| 15 | 02c: API `routes/` moves (RQ6) | 14 | done |
| 16 | 02c: Contracts grouping and regen (RQ8) | 15 | done |
| 17 | 02c: import-linter, eval imports and ban list, smoke strings (RQ6, RQ7, D8) | 15 | done |
| 18 | 02c: Rule R6 (RQ13) | 16, 17 | done |
| 19 | 02d: Web `shared/` split and `app/index.css` (RQ9, D13) | 02b merged; may run parallel to 02c | done |
| 20 | 02d: Test files into `tests/` folders (RQ10) | 02b merged; may run parallel to 02c | done |
| 21 | 02d: Rules R7, R8 (RQ13) | 19, 20 | done |
| 22 | 02e: Eval infra flatten, `tf.sh eval`, headers, stale paths (RQ11) | 02c, 02d merged | done |
| 23 | 02e: Secrets to `latest` (RQ11) | 22 | done |
| 24 | 02e: Additive session buckets (E1) and apply all envs (RQ12, D14) | 23 | done |
| 25 | 02e: Set `SESSION_BUCKET` on live services (RQ12) | 24 | done |
| 26 | 02e: Code rename to `SESSION_BUCKET`, remove old bucket from Terraform (RQ12) | 25 | in-progress |
| 27 | 02e: Staging and eval wipe, old-bucket delete (RQ12, D14) | 26, owner merged | todo |
| 28 | 02e: Prod wipe after owner release (RQ12, D14) | 27, owner prod release | todo |

## Task 1 — 02a: Engine constants, exports, bump
What it is: The engine becomes the single home of the shared limits and message (RQ1, D2).
What changes at a high level: Add `SESSION_TOO_LONG_MESSAGE` (the promoted API sentence, built from `MITI_MAX_*`), `TRANSCRIPT_MAX_TURNS`, `TRANSCRIPT_MAX_TURN_CHARS` to the engine constants, export them with `MODEL_KINDS` in `__all__`, add the smallest public accessor for evaluation lists only if missing, update the coding rule 5 sanction list. Bump `pyproject` one minor, add an `engine-vN` heading and `[Engine]` line, relock `uv.lock`.
Done when: New engine unit tests pass (constants importable from `onolys_engine`, message text and values pinned); `test_changelog` passes; `uv lock --check` clean; ruff and typecheck clean.

## Task 2 — 02a: API and eval import the engine constants
What it is: Remove the API and eval copies of the same constants.
What changes at a high level: API drops its own definitions of the three constants; `tasks/errors` and `transcript_input` import from the engine. Eval `error_catalog` replaces the hardcoded "25 minutes or 6000 words" text with an f-string over the engine constants. Eval `ModelKind` becomes `Literal[*MODEL_KINDS]`.
Done when: API tests for transcript limits and error mapping pass; eval error-catalog tests pass; `grep -rn "= 5_000\|exceeds {MITI" onolys eval` hits engine only; `grep "25 minutes or 6000" eval` returns 0.

## Task 3 — 02a: Eval reads engine facts; CodedSpan swap
What it is: Eval stops keeping its own copies of engine facts (D17, owner-resolved).
What changes at a high level: Delete eval's `EVALUATION_IDS`, `LINE_EVALUATIONS`, `EVALUATIONS_WITHOUT_REASONS` and the `miti.yaml` `evaluations:` key; read them from the engine (sort by an engine-derived key if the UI needs a fixed order, check `miti` stays first). Replace eval `CodedSpan`/`TimeSpan`/`TurnSpan` with the engine's `CodedSpan | None` (`isinstance` becomes `start_ms is not None`). Regenerate eval web generated types via `gen_contract.py` and fix web usages.
Done when: Eval core, backend and web tests pass (manifest, gold, convert, uploads validation, web `api` types); grep shows no literal evaluation lists in eval and no `class TimeSpan`/`TurnSpan`; no drift test added; eval web typecheck clean.

## Task 4 — 02a: Rule R4
What it is: Land the rule that the engine stands alone.
What changes at a high level: Add coding rule 20 and core rule 3; reword any rule text whose paths changed in this phase.
Done when: `repo-docs-links` and rules-doc checks pass in CI; phase gate greps are 0; all required CI jobs green and under 5 minutes.

## Task 5 — 02b: Engine data moves to `config/`
What it is: Separate engine YAML/MD/JSON from code (RQ3).
What changes at a high level: `git mv` evaluations, shared, schemas, protocols and the transcript schema under `config/`; `combos.yaml` goes to `config/contracts/`. Update the five pipelines' `../shared` refs, the `constants.py` directory constants, `Engine.load`, `schema_path()`, `fixtures.py`, engine tools, README, wheel test fixtures, API `engine_data` helper, web `package.json` `gen:api` path and `sample.test.ts`, `path-filters.yml`, and the eval image-scope test path.
Done when: `test_wheel_contents.py`, engine loader and report tests, web `sample.test.ts`, `test_path_filters` and `test_check_image_scope` pass in CI; `Engine.load("miti")` works from the built wheel; old-path grep returns 0.

## Task 6 — 02b: Combo to AllowedPipeline rename
What it is: "Combo" disappears from code (RQ17, D11).
What changes at a high level: `combos.yaml` becomes `allowed_pipelines.yaml`; rename `Combo`, `Engine.combo`, `ResolvedCombo`, `load_combos`, `COMBOS_*` to the allowed-pipeline names; update eval `catalog.py` and every `.combo` caller in the same commit. No alias.
Done when: Renamed engine combos/loader tests, `test_llm_code`, eval catalog tests pass; the acceptance-5 grep over `*.py *.yaml *.ts*` returns 0 (any eval-only "model combo" wording reviewed and recorded).

## Task 7 — 02b: Engine code moves to `implementation/`
What it is: The code half of the engine layout (RQ3, D3, D12).
What changes at a high level: Leaf-first `git mv`: `utils`, then `llm` (with the four merges), `scoring`, `report`, `core`, then `steps/<stage>` with `steps/common`. `__init__`, `public`, `support`, `CHANGELOG.md` stay at top. Tests move under `tests/implementation/` mirroring the layout; fix `parents[n]` levels; no package folder named `docs` or `web`.
Done when: Full moved engine test tree passes in CI including goldens unchanged and `Engine.evaluations()` returning the same five names; `from onolys_engine.support import evaluate` works; ruff and typecheck clean.

## Task 8 — 02b: YAML headers and loader docstrings
What it is: Every loaded YAML names its loader and class, and back (RQ4).
What changes at a high level: Add a header to engine `config/**` YAML, the listed `onolys/infra/*.yaml`, and eval `miti.yaml`; add the YAML name to each loader docstring (JSON loaders: docstring only). Dataset YAML excluded.
Done when: A new test greps both directions (header names loader, docstring names YAML) and passes; YAML still parses in existing loader tests.

## Task 9 — 02b: Protocol Pydantic model
What it is: Typos in `protocol.yaml` fail at load (RQ5, D9).
What changes at a high level: Add a checked model (extra forbid) for the ten top-level keys in `core/protocol.py`; `ProtocolInfo.data` stays a dict from `model_dump`.
Done when: Unit tests pass for a typo key failing load and the committed protocol loading; golden protocol hashes unchanged; existing step tests using `protocol.data` pass.

## Task 10 — 02b: Prices validation
What it is: Bad price files fail loud (RQ5, D10).
What changes at a high level: Add a `PriceFile` model (non-negative finite rates, `rate_as_of` required with rates, extra forbid) used by `PriceBook.from_yaml`; raise `ConfigError` on bad files.
Done when: Unit tests pass for negative rate, missing `rate_as_of` and unknown key failing; an engine test loads the committed `onolys/infra/prices.yaml`; existing price/usage tests pass.

## Task 11 — 02b: Engine bump, changelog, rule R5
What it is: Close the engine-touching phase (RQ13, RQ14).
What changes at a high level: Bump `pyproject` one minor, add `engine-vN` heading and `[Engine]` line, relock root `uv.lock`; add coding rule 21 and core rule 4; reword coding rules 4 and 11 path text.
Done when: `test_changelog` passes; `uv lock --check` clean; docs-link check green; all required CI jobs green and under 5 minutes.

## Task 12 — 02c: API `utils/` moves
What it is: Create the bottom API layer (RQ6, D16).
What changes at a high level: Move `constants config errors ids audio_formats paths` to `utils/`; then merge `logs`+`log_privacy` into `utils/log.py` (rename the privacy `make_handler` to `make_structured_handler`), `http`+`auth/cache` into `utils/http.py` (`ClientInfo` moves in), plus `request_body`, `transcript_input` pure parts, `api_docs`. Update eval `logs.py` import. Tests move to `tests/utils/` (`test_logs` becomes `test_log`).
Done when: Moved utils tests, logging and http tests pass in CI; old-path greps return 0; ruff and typecheck clean.

## Task 13 — 02c: API `external/` moves
What it is: Outside-service wrappers get one home (RQ6, D5, D7, D18).
What changes at a high level: Create `external/{firestore,gcs,firebase_auth,cloud_tasks,stt,email,voice}`; split `resend.py` and `firebase_links.py`; the queue takes its task-name function by constructor, wired in `app.py`; voice adapter moves whole, with feature imports inverted or injected. Tests move to `tests/external/<service>/`.
Done when: Moved external tests pass, including queue naming injection and email split tests; `external` imports only `utils` (checked by import-linter at Task 17); eval imports of moved modules updated.

## Task 14 — 02c: API feature-folder splits
What it is: Dissolve `data/` and merge small modules (RQ6, D4, D6).
What changes at a high level: Split `data/models` and `data/docs` into `sessions/{models,docs}` and `usage/docs` (with `UserDoc`); merge `tasks/claims` into `tasks/runner`; move `store_transcript` to `sessions/inputs` and `canonical_audio_ref` to `transcribe`. `data/` is deleted.
Done when: Session, usage, rating, tasks-runner and transcription tests pass in their new locations; `data/` does not exist; old-path greps return 0.

## Task 15 — 02c: API `routes/` moves
What it is: All endpoints live in `routes/` (RQ6).
What changes at a high level: One commit per route file (health, sessions, transcript, audio, rating, runs, usage, voice, email, tasks, plus `local_blob`, `dev_docs` with `static/`); update the `app.py` include list, `gen_contracts.py` imports, wheel exclude. Route tests move to `tests/routes/test_<service>.py`.
Done when: Route tests and `test_public_contract` pass; `/v1/_fake_blob` URL unchanged; API tree matches acceptance 1.

## Task 16 — 02c: Contracts grouping and regen
What it is: Group the 22 public schemas (RQ8).
What changes at a high level: `git mv` into six group folders; `gen_contracts.py` keys `<group>/<stem>`, writes group paths, `$id` unchanged; update every reader and docstring; regenerate `openapi.json` and web `schema.d.ts`.
Done when: `gen_contracts.py --check`, `test_public_contract`, rating validate test and web `errors.test.ts` pass; `git diff --exit-code` on `openapi.json` and contracts clean in CI.

## Task 17 — 02c: import-linter, eval imports, ban list
What it is: Enforce the layers and the eval boundary (RQ6, RQ7, D8).
What changes at a high level: Replace the four import-linter contracts with the layer contracts; update eval imports to `external`/`utils` only; replace eval `banned-api` with a ban on feature packages; update `eval-ci`/`eval-deploy` smoke import strings.
Done when: `lint-imports` passes; ruff passes in `onolys/api` and `eval/backend`; acceptance-2 and 3 greps return 0; eval backend tests pass in CI.

## Task 18 — 02c: Rule R6
What it is: Land the API layout rule (RQ13).
What changes at a high level: Rewrite coding rule 1 (three layer folders), update rule 5 log path and rule 10 constants paths.
Done when: Docs link check green; all required CI jobs green and under 5 minutes; jscpd report read for new clones.

## Task 19 — 02d: Web `shared/` split and `app/index.css`
What it is: Dissolve `src/shared/` (RQ9, D13).
What changes at a high level: Move `ErrorCard` to `src/api/`, `codedSpan`/`CodedSpanFields` to `features/upload/`, `goal`/`SetupFields` to `features/session/`, `codepoints` to `features/report/`; tests follow to `tests/features/<owner>/`; `styles/index.css` to `app/index.css` (`main.tsx`, README). Delete `shared/` and `styles/`.
Done when: Web vitest suite including the design-system `boundary.test.ts` passes in CI; typecheck and lint clean; acceptance 11 holds.

## Task 20 — 02d: Test files into `tests/` folders
What it is: Every test file lives in a `tests/` folder (RQ10).
What changes at a high level: Move CI-script, eval CI-script and infra-script tests (and the cjs path-filter test plus cases JSON) into sibling `tests/`; rename `firebase/rules-test` to `tests/`; fix sibling-path levels; update workflow paths, `package.json`.
Done when: Moved script tests, firebase rules tests and workflows run green in CI; `git ls-files | grep -E 'test_|\.test\.' | grep -v '/tests/'` returns 0.

## Task 21 — 02d: Rules R7, R8
What it is: Land test-location and web-shared rules (RQ13).
What changes at a high level: Add infra rule 3 and design rule 7; fix doc links broken by moves.
Done when: Docs link check green; all required CI jobs green and under 5 minutes.

## Task 22 — 02e: Eval infra flatten, `tf.sh eval`, headers, stale paths
What it is: Make eval infra a normal root (RQ11).
What changes at a high level: Flatten `isolated-environment/` into `eval/infra/`; commit `eval/infra/eval/backend.hcl` and `terraform.tfvars`; add `tf.sh eval` (skip `environment` var); fix `eval-ci` paths; add header lines to both environment modules; fix stale paths in infra README, `services.tf`, `identity.tf` and `api constants.py` comment.
Done when: Terraform fmt/validate and tftests pass in CI; `tf.sh eval plan` runs; `tf.sh` script tests pass.

## Task 23 — 02e: Secrets to `latest`
What it is: Drop pinned secret versions (RQ11).
What changes at a high level: Remove `secret_versions` variables, locals, validations and references in all four Terraform places; use `latest`; update tftests, both READMEs and the infra reference doc. No live checks.
Done when: `terraform test` passes for product and eval modules; `grep -rn "secret_versions\|TF_VAR_secret_versions"` returns 0.

## Task 24 — 02e: Additive session buckets and apply (E1)
What it is: Step 1-2 of the cutover (RQ12, D14).
What changes at a high level: Add `session_bucket_name` and `google_storage_bucket.sessions` with same CORS, lifecycle, IAM (incl. STT prefix condition); keep the old bucket marked temporary; add `SESSION_BUCKET` beside `AUDIO_BUCKET`. Agent applies E1 to staging, eval, prod.
Done when: `tf.sh <env> plan` shows additions only before apply; `gcloud storage buckets describe` confirms CORS and IAM on all three new buckets; tftest for new bucket passes.

## Task 25 — 02e: Set `SESSION_BUCKET` on live services
What it is: Required before merge, since new code needs the var at boot (step 3).
What changes at a high level: Agent runs `gcloud run services update --update-env-vars` on every live service (api, worker, voice, eval backend, worker) in all three envs, keeping `AUDIO_BUCKET`.
Done when: `gcloud run services describe` shows `SESSION_BUCKET` on every service in every env; result recorded.

## Task 26 — 02e: Code rename and old-bucket removal
What it is: Step 4 (RQ12).
What changes at a high level: Rename `AUDIO_BUCKET`/`audio_bucket` to `SESSION_BUCKET`/`session_bucket` in code, `eval-deploy.yml`, `.env.example`, tests; remove old `audio` resource, IAM and variable from Terraform. Owner merges.
Done when: Settings, config and bucket-path tests pass in CI; acceptance-14 grep returns 0; `terraform test` green; staging then eval smoke (upload, transcribe, report, signed PUT) clean after deploy.

## Task 27 — 02e: Staging and eval wipe, old-bucket delete
What it is: Step 5, irreversible (D14).
What changes at a high level: Per env, after clean smoke: confirm eval collections hold no dataset content; bulk-delete session/run/report collections per project and verify empty; reset `active_runs` and daily usage counters; remove `AUDIO_BUCKET` from live services; empty and delete the old bucket; apply merged state. `DATASETS_BUCKET` untouched. Write collection list and reset into the PR body.
Done when: Collections verified empty; old buckets absent in `gcloud storage buckets list`; `tf.sh <env> plan` shows no changes; users not blocked by `max_active_runs`.

## Task 28 — 02e: Prod wipe after owner release
What it is: Step 6 (owner triggers release; agent runs ops).
What changes at a high level: After the owner's prod release carrying 02e and a clean prod smoke, repeat Task 27 for prod. No prod Terraform apply from `main` before the release.
Done when: Prod smoke clean; collections empty, counters reset, old buckets gone; prod plan clean; acceptance 14 and 15 hold.

## Manual steps (owner)
- Review and merge each phase PR (02a-02e); agents never merge.
- Trigger the prod release carrying 02e (blocks Task 28).
- Redeploy all envs later so services pick up secrets `latest`.
