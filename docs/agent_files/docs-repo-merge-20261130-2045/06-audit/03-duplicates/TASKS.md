---
status: done
summary: Scoped stage 03 PRs covering all 32 ranked duplicate findings, then the blocking jscpd check
date: 2026-12-01
---
# Tasks for 03 Duplicates

Use [06 Audit R11](../PRD.md), the [master tasks](../TASKS.md), and the [ranked report and approved defaults](../../../chore-audit-20261201-0350/report.md). Start implementation after stage 02 merges. Each row is a scoped PR. Branch each PR off current main, and merge the prerequisite and any PR that touches the same files before starting the dependent PR. Rows with no shared prerequisite or files can run two at a time. Use the existing product, eval and repository CI gates.

U01–U15 merged. [#167](https://github.com/Onolys/onolys/pull/167) removed two remaining clones in deployment and ownership checks. [#169](https://github.com/Onolys/onolys/pull/169) removed three remaining clones in engine checks. The [pinned scan on main at `a3ba4099`](https://github.com/Onolys/onolys/actions/runs/46721629883/job/142908305378) found zero configured clones.

| Task | Scope | Findings | Depends on | Status |
| --- | --- | --- | --- | --- |
| U01 | Product API run reservation and shared projections | F-014, F-026 | 02 | done · [#146](https://github.com/Onolys/onolys/pull/146) |
| U02 | Engine default routes and volley settings | F-012, F-029 | 02 | done · [#147](https://github.com/Onolys/onolys/pull/147) |
| U03 | Audio upload rules and speaker samples across product and eval | F-015, F-018 | U01 | done · [#148](https://github.com/Onolys/onolys/pull/148) |
| U04 | Product API runtime config single home | F-011 | U03 | done · [#149](https://github.com/Onolys/onolys/pull/149) |
| U05 | Route, STT and voice provider maps | F-016, F-027, F-028 | U02, U04 | done · [#152](https://github.com/Onolys/onolys/pull/152) |
| U06 | Eval price estimates and dataset metadata | F-060, F-146 | U02 | done · [#151](https://github.com/Onolys/onolys/pull/151) |
| U07 | Terraform environment module and eval Firebase config | F-013, F-033 | U04, U05 | done · [#153](https://github.com/Onolys/onolys/pull/153) |
| U08 | Infra scripts: test users, secret seeding, live tfvars | F-030, F-031, F-032 | 02 | done · [#150](https://github.com/Onolys/onolys/pull/150) |
| U09 | Firebase CLI pin in workflows | F-034 | D13, U07 | done · [#157](https://github.com/Onolys/onolys/pull/157) |
| U10 | Shared web build policy | F-020 | D12, U07 | done · [#156](https://github.com/Onolys/onolys/pull/156) |
| U11 | Authenticated fetch replay and auth pages | F-019, F-050 | D06, U10 | done · [#158](https://github.com/Onolys/onolys/pull/158) |
| U12 | Design-system tables and product report duplicates | F-038, F-154 | D06, D12, U11 | done · [#162](https://github.com/Onolys/onolys/pull/162) |
| U13 | Product web MITI catalog and shared feature code | F-021, F-172 | D05, U12 | done · [#163](https://github.com/Onolys/onolys/pull/163) |
| U14 | Eval web design-system reuse, clipboard and local helpers | F-042, F-045, F-022, F-157 | U12, U13 | done · [#166](https://github.com/Onolys/onolys/pull/166) |
| U15 | Eval web config, API types and test setup | F-055, F-056, F-161 | U14, U06 | done ([#168](https://github.com/Onolys/onolys/pull/168)) |
| U16 | 03a: make the jscpd CI check blocking | — | U01–U15 | done · [#171](https://github.com/Onolys/onolys/pull/171) |

Parallel starts after 02: U01 with U02 or U08. Later pairs: U03 with U06 (after U01 and U02 merge); U05 with U10; U09 with U11 once their prerequisites merge.

## U01 — Product API run reservation and shared projections

Unify: `start_first_run` and `start_run` in `onolys/api/src/onolys_api/pipeline/reservations.py` (F-014) into one transaction taking the first-run or rerun/retry policy as input. Unify pointer removal (`data/docs.py` and `sessions/publication.py`), usage projection (`usage/limits.py` and `usage/routes.py`) and document reference assembly (`sessions/creation.py`, `pipeline/start.py`, `sessions/input_routes.py`) (F-026).

Single source: one reservation transaction; one feature-owned pointer operation, document reference builder and usage projection.

Preserve: transcript pinning, first-run quota feedback, retry counts, progress resets, one-time charges, existing result shapes and transaction boundaries. Verify with the product API reservation, usage and session tests in the product CI jobs.

## U02 — Engine default routes and volley settings

Unify: delete `_GEMINI`, `_CLAUDE`, `DEFAULT_ROUTES` and `DEFAULT_PRESETS` in `onolys/engine/src/onolys_engine/constants.py` and their loading in `llm/routes.py`; require a routes file (`ConfigError` otherwise) (F-012). Give the `segment.volleys` step one default policy for minimum words, minimum characters and question breaks, instead of five identical pipeline entries (F-029).

Single source: `onolys/infra/*/routes.yaml` for routes; the segmentation step for volley defaults. Engine tests point at `onolys/infra/staging/routes.yaml`.

Preserve: prod and eval already set `ROUTES_FILE`; one complete pipeline per evaluation (rule 4); intentional per-pipeline overrides; eval slot metrics reading the same effective settings. Bump the engine version and changelog and relock. Verify with engine, product API and eval CI jobs.

## U03 — Audio upload rules and speaker samples across product and eval

Unify: eval's five audio signatures and media-type mapping (`eval/backend/src/onolys_eval_backend/uploads/validation.py`) with `onolys/api/src/onolys_api/audio/rules.py` and `constants.py`; share the signed-upload ceiling (eval `constants.py` `MAX_AUDIO_BYTES` vs the 300 MiB product value) (F-015). Share one transcript speaker projection for eval `uploads/validation.py` and product `sessions/inputs.py` (F-018).

Single source: product API audio detection, accepted media types and signed-upload ceiling; one speaker projection with filtering and truncation options.

Preserve: eval's extension agreement check, intentional MIME acceptance and separate multipart ceiling; product's unknown-speaker skip, snippet cap and turn count; response shapes and clinician-selection rules in callers. Verify with product API and eval backend upload tests.

## U04 — Product API runtime config single home

Unify: Settings defaults in `onolys/api/src/onolys_api/config.py`, `constants.py` (`STT_TIME_LIMIT_S`, the 1200 s ceiling, the 20-minute fallback), `onolys/infra/modules/environment/variables.tf` and `onolys/api/.env.example` (F-011).

Single source: infra passes every deployed value; Settings keeps no second default (or Terraform drops its default). `max_audio_s` comes from `stt_providers.yaml`. Delete `constants.STT_TIME_LIMIT_S`.

Preserve: current deployed values per environment, config guards and local `.env.example` startup. Verify with product API config tests and the infra checks in the repository CI job.

## U05 — Route, STT and voice provider maps

Unify: Gemini route defaults and the Claude preset repeated in `onolys/infra/prod/routes.yaml` and `staging/routes.yaml` (F-016). Merge the identical `stt_providers.yaml` and the voice map that differs only by a comment into one each under `onolys/infra/`; update loaders, `onolys/api/Dockerfile` and `eval/backend/Dockerfile` (F-027). Make eval resolve STT through the shared loader at `onolys/api/src/onolys_api/config.py`, not its own path and filename in `eval/backend/src/onolys_eval_backend/services.py` (F-028).

Single source: one reusable route settings block; one STT map and one voice map; the shared provider loader with an explicit missing-map policy.

Preserve: each environment's effective routes and the declared production preset; staging-only breakage presets; eval's provider language adaptation. Verify each resolved route in engine and API tests and the Docker build jobs in CI.

## U06 — Eval price estimates and dataset metadata

Unify: cost estimates in `eval/backend/src/onolys_eval_backend/scheduler/state.py`, `costs.py` and `onolys/engine/src/onolys_engine/llm/litellm_client.py` through the common price source and resolver (F-060). Partly closed by #134: the `eval/core/src/onolys_eval/run.py` single-engine run path no longer exists, so only the remaining three callers need work. Derive `DatasetMetadata` in `eval/backend/src/onolys_eval_backend/catalog.py` from `DatasetManifest`, and import `COUNT_IDS` and `GLOBAL_IDS` into `eval/fixtures/compare/builder.py` from `onolys_eval.gold` (F-146).

Single source: `onolys/infra/prices.yaml` through one resolver; `DatasetManifest` and the gold ids.

Preserve: explicit unknown rates, parity among engine, scheduler and report for the same model and token use, the catalog response shape. Verify with eval core and backend tests. Bump the engine version, changelog and lock if engine code changes.

## U07 — Terraform environment module and eval Firebase config

Unify: Firestore, audio bucket, queue, scheduler, IAM, secret shells and the custom Firebase role repeated in `onolys/infra/modules/environment`, `eval/infra/modules/environment` and `eval/infra/isolated-environment/deployer.tf` (F-013). Share Hosting headers, SPA rewrite and emulator settings between `eval/firebase.json`, `onolys/web/firebase.json` and `onolys/firebase/firebase.json`; relocate eval Firebase deployment config (F-033).

Single source: shared Terraform modules and Firebase defaults under `onolys/`, with eval inputs passed explicitly (CSP origins, target, path).

Preserve: separate eval GCP project, state, database, bucket rules, permissions, deny-all Firestore rules and separate index set. Run a plan-parity check and handle resource-address moves (`moved` blocks) before any apply. Update CI path filters and config tests together. Verify with the infra checks, eval and prod config tests in CI.

## U08 — Infra scripts: test users, secret seeding, live tfvars

Unify: `create-test-user.py` and its tests (F-030), `seed-secrets.py` (F-031) and `live-tfvars.py` (F-032), each duplicated between `onolys/infra/scripts/` and `eval/infra/scripts/`.

Single source: the `onolys/infra/scripts/` CLI and common tests. Add eval's allowlist seeding as an explicit option on the SDK-backed seeder. Share the Cloud Run reader and tfvars renderer, passing target, output path, variable mapping and 404 policy.

Preserve: eval stays restricted to its project, eval-only settings stay scoped to eval, each environment keeps its output path. Test that eval remains restricted. Script docs (F-124) stay in the docs stage. Verify with the infra script tests in CI.

## U09 — Firebase CLI pin in workflows

Unify: the Firebase CLI version 15.37.0 declared in `prod-ci.yml`, `prod-nightly.yml`, `eval-ci.yml`, `eval-deploy.yml`, `prod-deploy-staging.yml`, `prod-deploy-prod.yml` and `_deploy-hosting.yml` (F-034). Partly closed by #108: the preview and cleanup workflows named in the finding no longer exist.

Single source: one pinned version resolved in the shared Firebase setup (`.github/actions/setup-emulators`) and reusable workflow.

Preserve: each job's environment, authentication and cache key behaviour. D13 and U07 change the same workflows, so branch after both merge. Verify with the existing prod, eval and repository gates.

## U10 — Shared web build policy

Unify: compiler options in `onolys/web/tsconfig.json` and `eval/web/tsconfig.json`, base ESLint plugins, globals and the raw HTML restriction in both `eslint.config.js`, and eval build wiring in `eval/web/vite.config.ts` (F-020).

Single source: shared TS, ESLint and Vite configuration under `onolys/`. App roots, dependency resolution and app-specific rules are passed explicitly.

Preserve: each app's typecheck, lint, build and test entry points. Verify with the product and eval web CI jobs.

## U11 — Authenticated fetch replay and auth pages

Unify: bearer-token attach, one forced-refresh retry on 401 and expired-session callback in `eval/web/src/transport/authFetch.ts` and `onolys/web/src/api/client.ts` (F-019). Share the submit state, email and password controls and Google action in `Login.tsx` and `Signup.tsx`, and the code-check hook in `AuthAction.tsx` (F-050; `parts.tsx` already holds some shared pieces).

Single source: shared web authenticated replay; shared form and code-check hook in `onolys/web/src/design-system/auth`.

Preserve: product idempotency and version headers, eval's 403 policy, replayable request bodies, autocomplete and flow-specific validation, stale-result guards. Verify with product and eval web unit tests and the web E2E job.

## U12 — Design-system tables and product report duplicates

Unify: the three table systems (DS `Table`, eval `DataTable`/`Disclosure` with their CSS in `onolys/web/src/design-system/styles/base.css`, and the stacked table in `onolys/web/src/features/report/CodedTranscriptDialog.tsx`) (F-038). Replace `LINK`, `Page` in `onolys/web/src/app/placeholders.tsx`, `Section` in `ReportSections.tsx`, and `TH`/`CELL` in `CodedTranscriptDialog.tsx` with the DS and `reportText.ts` versions (F-154). The Login and Signup clone in F-154 is handled in U11.

Single source: one DS table component and `Disclosure`, used by both apps.

Preserve: no sideways scroll at supported widths (design rules 1 and 4), stacked rows on narrow screens, keyboard behaviour and eval table state. Verify with product and eval web unit tests, builds and browser CI.

## U13 — Product web MITI catalog and shared feature code

Unify: the ten MITI behavior IDs and names in `onolys/web/src/features/rating/miti-items.ts` and `report/sample.ts` (F-021), from the engine contract where practical. Move the cross-feature `ErrorCard`, `SetupFields`, `saveGoal` and code-point helpers out of single feature folders into a shared spot (F-172).

Single source: one MITI display catalog; one shared module per cross-feature helper.

Preserve: domain explanations and illustrative evidence in the sample report, import direction rules (the repository import-direction check), rating inputs and the report display. D05 changes rating and report routes, so branch after it. Verify with product web tests and the repository checks.

## U14 — Eval web design-system reuse, clipboard and local helpers

Unify: use DS `ConfirmDialog`, `Progress`, `Spinner`, `formatDate` and `formatElapsed` in `eval/web/src` (F-042). One `mergeRunStatus`, one `comboLetter`, one `NA` type, one naText, one `errorMessage`, one `enqueue_failed` entry, one stat tile, one toggle chip group, `AppDialog` everywhere (F-045). One clipboard action with accessible feedback and one selectable JSON block across `RunConfigDialog.tsx`, `JsonViewer.tsx`, `ui/CopyButton.tsx` and `onolys/web/src/features/report/ReportIdDetails.tsx` (F-022). Delete the pass-through `Overview.tsx` and `MoreAnalysis.tsx` (F-157).

Single source: DS components and format helpers; shared helpers in eval `ui/`; one clipboard component or hook in the design system.

Preserve: display wording, timing and manual-copy fallback; `comboLetter` behaviour for index 26 and above (pick one and keep its test); the compare fallback to `ReportView`. D12 deletes some eval exports, so branch after it. Verify with eval web unit tests and the eval web CI job.

## U15 — Eval web config, API types and test setup

Unify: deployment-specific log and auth settings in `eval/web/src/run/logsUrl.ts` and `config.ts` become validated build settings per environment (F-055). Replace the hand-written API mirrors in `api.ts`, `compare/compareApi.ts`, `matrix.ts`, `run/errorCatalog.ts` and `constants.ts` with types generated from the eval backend OpenAPI, using `openapi-fetch` (D12 removes it from eval web; add it back here); serve the error catalog and plan count from the backend or keep `matrix.ts` with the shared fixture per owner decision 4 (F-056). Use one setup helper for the `RunView` cases in `eval/web/src/Runs.test.tsx` (F-161).

Single source: the eval backend OpenAPI; build settings per environment.

Preserve: log links using the configured target, runtime response validation where the backend schema is loose, and each test's visible assertions. Regenerate any checked-in generated types. Verify with eval backend contract tests and the eval web CI job.

## U16 — 03a: make the jscpd CI check blocking

After U01–U15 merge, run jscpd with the current `.jscpd.json` policy on main and confirm zero configured duplicates. Then, in a dedicated PR, add the threshold to `.jscpd.json` and make the `repo-duplicates` job in `.github/workflows/repo-checks.yml` fail on duplicates. Update its comment and summary title, which still say report only.

Verification for [#171](https://github.com/Onolys/onolys/pull/171):

- The [clean duplicate job](https://github.com/Onolys/onolys/actions/runs/46722060565/job/142909855026) and [repository gate](https://github.com/Onolys/onolys/actions/runs/46722060565/job/142910126502) passed with zero clones.
- The two inert files in [disposable PR #172](https://github.com/Onolys/onolys/pull/172) produced one clone. Both [`repo-duplicates`](https://github.com/Onolys/onolys/actions/runs/46722086867/job/142909948455) and [`repo-required`](https://github.com/Onolys/onolys/actions/runs/46722086867/job/142910186709) failed. The summary and [JSON report artifact](https://github.com/Onolys/onolys/actions/runs/46722086867/artifacts/15526149148) remained available. The proof PR was closed without merging.
- The job also checks the exact clone count because jscpd rounds the percentage before applying the threshold. The 5-minute timeout, pinned scanner, scan paths, formats, minimums and ignore patterns stayed the same.
