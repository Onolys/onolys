---
status: draft
summary: One root `.github/workflows/` with `prod-*`, `eval-*` and shared `repo-*` workflows, routed by one path-filter file. Eval deploys only on eval or shared-code changes, product never deploys on eval-only changes. Adds an import guard, a report-only jscpd job and a docs link check. Cutover moves eval's deploy identity (vars, WIF, environment) to `Onolys/onolys`, then debugs the "Dataset catalog unavailable." 503 on eval.onolys.com.
date: 2026-11-30
---
# PRD: 04 CI/deploy split

Repo/branch: Onolys/onolys / `docs/repo-merge` · Depends on: 01 (layout, root-context Dockerfiles), 02 (`onolys/web` shared UI, eval web alias), 03 (`onolys/infra/models.yaml` baked into eval image, required manifest `endpoint`) · Owns: `.github/workflows/**`, `.github/actions/**`, `.github/path-filters.yml`, root `scripts/ci/**` new guards, `.jscpd.json`, eval deploy cutover, catalog 503 fix · Does NOT own: rule text (05), the move (01), audit and jscpd flip to blocking (06).

## TL;DR
Merged repo, two independent pipelines. Product: `prod-ci`, `prod-deploy-staging`, `prod-deploy-prod`, `prod-nightly`, `prod-pr-preview(-cleanup)`. Eval: `eval-ci`, `eval-deploy`. Shared: `repo-checks` (import guard, jscpd report, docs links, actionlint, path-filter tests). One file `.github/path-filters.yml` decides what each change touches; the same file routes CI on PRs and gates deploys on main. Deploys and main-push CI compare head against the commit of the last successful run of the same workflow on main, so skipped, cancelled, failed or partly failed runs never lose a change. Eval keeps its GCP project `onolys-eval`; only its GitHub-side identity moves.

## Problem
- Two repos, two CIs, two deploy chains; after the merge a naive root CI would deploy everything on every commit [verified: `deploy-staging.yml` runs on every green main push, no path filter].
- Eval image bakes in `onolys/api`, `onolys/engine` and (03) `onolys/infra/models.yaml`; eval web aliases into `onolys/web` (02). These must trigger eval; nothing else in `onolys/` may.
- Eval deploy identity lives in the old repo. `Onolys/onolys-eval` vars `GCP_PROJECT WIF_PROVIDER DEPLOYER_SA HOSTING_SITE VITE_FIREBASE_*`, environment `eval` [verified: `gh variable list`]. WIF provider condition is `assertion.repository=='Onolys/onolys-eval' && ref=='refs/heads/main'` [verified: `eval/infra/isolated-environment/deployer.tf:12`], so the new repo cannot deploy until Terraform changes.
- Eval CI job `eval-backend-emulators` takes ~9.5 min on the latest green run (19:52:45 to 20:02:19), over infra rule 1 (5 min) [verified: `gh run view`].
- Nothing enforces "no `eval/` imports in `onolys/`", duplicate code, or doc links today.
- Deployed eval returns HTTP 503 "Dataset catalog unavailable." [verified: user report; `catalog.py:180,199` `except Exception` swallows the cause]. After 03, a required manifest `endpoint` makes old bucket manifests fail validation.

## Goals / Non-Goals
**Goals:** path-split CI and deploy per matrix below; import guard; jscpd report-only; link check; secrets/WIF cutover (agent-run); catalog 503 root-caused and logged; infra-rules compliance.
**Non-Goals:** flipping jscpd to blocking (06); rule text (05); per-component eval deploys; eval nightly or eval PR previews; changing eval's GCP project; Terraform for prod/staging.

## Requirements

### R1 Workflow inventory
| Old (product / eval) | New | Change |
|---|---|---|
| product `ci.yml` (`CI`) | `prod-ci.yml` (`prod-ci`) | jobs renamed `prod-*` (unique check names); paths `onolys/`; area gate |
| eval `ci.yml` | `eval-ci.yml` (`eval-ci`) | `guards` -> `eval-guards`; emulator job sharded (R7) |
| product `deploy-staging.yml` | `prod-deploy-staging.yml` | `workflows: [prod-ci]`; scope gate (R3) |
| product `deploy-prod.yml` | `prod-deploy-prod.yml` | rename only; tag/dispatch driven, no path gate |
| product `nightly.yml` | `prod-nightly.yml` | calls `prod-ci.yml`; product-only |
| `pr-preview.yml`, `pr-preview-cleanup.yml` | `prod-pr-preview*.yml` | `paths` re-rooted; product-only |
| product + eval `_deploy-cloudrun.yml` | one `_deploy-cloudrun.yml` | merge: eval's is a strict subset of product's. Input `env` (staging/prod) becomes `environment` (any name); eval passes `eval` |
| eval `deploy-eval.yml` | `eval-deploy.yml` | `workflows: [eval-ci]`; `EVAL_*` vars; `--config eval/firebase.json`; scope gate |
| (new) | `repo-checks.yml` | shared guards; deviates from the two-prefix lock because these checks span both trees |
| `.github/actions/setup-emulators`, `setup-ffmpeg` | unchanged | `setup-emulators` firebase paths -> `onolys/firebase` (01 seam) |

### R2 Trigger matrix (change path x job)
Rows are changed paths; columns are what runs. "CI" = test jobs; "Deploy" = main only.

| Changed path | prod-ci | eval-ci | repo-checks | staging deploy | eval deploy | prod deploy |
|---|---|---|---|---|---|---|
| `eval/**` | no | yes | yes | no | yes | no |
| `onolys/api/**`, `onolys/engine/**` | yes | yes | yes | yes | yes | tag only |
| `onolys/web/**` | yes | yes (eval web) | yes | yes | yes | tag only |
| `onolys/infra/{models,prices}.yaml`, `onolys/infra/staging/{routes,stt_providers}.yaml` (config moved by 03) | yes | yes | yes | yes | yes | tag only |
| other `onolys/**` (infra tf, firebase, scripts; not the four config files above) | yes | no | yes | yes | no | tag only |
| `pyproject.toml`, `uv.lock` (one lock) | yes | yes | yes | yes | yes | tag only |
| `.dockerignore` (root, api image only) | yes | no | yes | yes | no | tag only |
| `docs/**` only | no | no | links + jscpd | no | no | no |
| `scripts/ci/**`, `.github/actions/**`, `_deploy-cloudrun.yml`, `path-filters.yml` | yes | yes | yes | yes | yes | tag only |
| `.github/workflows/prod-*` | yes | no | yes | yes | no | tag only |
| `.github/workflows/eval-*` | no | yes | yes | no | yes | no |
| `eval/scripts/ci/**` | no | yes | yes | no | yes | no |
Prod deploy is a manual tag/dispatch promoting the staging SHA, so eval-only commits never move it [verified: `deploy-prod.yml` `resolve` reads the staging-running SHA].
`prod-pr-preview` runs on the `onolys/api|web|engine|infra/models.yaml|infra/*/*.yaml` paths plus root `pyproject.toml`, `uv.lock`, `.dockerignore`, its script and workflow file; never on `eval/**`.

### R3 Path filter design and deploy gate
- Single `.github/path-filters.yml` with flags `prod`, `eval`, `docs`, plus the per-package flags `prod-ci` uses today (engine, api, web, infra, rules) re-rooted; anchors keep it transitive as now [verified: `ci.yml` filter]. Consumed by `dorny/paths-filter` (already pinned in `ci.yml`).
- No `on.paths` on CI workflows. Each CI workflow always starts, a `changes` job computes flags, a final `*-required` job always runs and passes when nothing was selected. Reason: a workflow skipped by `on.paths` leaves a required check pending forever.
- PRs: flags from the PR diff. Push to main: the workflow's area flags diffed against the head commit of the last successful push-triggered run of the same CI workflow on main (`scripts/ci/last_green.py` via `gh api`; fail open = all jobs on); area untouched -> all jobs skipped, gate green; area touched -> all jobs forced (today's exact-candidate behaviour). Main push concurrency changes to `cancel-in-progress: false` so no main commit loses its CI.
- Deploys: the reusable `_deploy-scope.yml` runs `dorny/paths-filter` with `base: <head_sha of the last successful workflow_run-triggered run of this deploy workflow on main>` (GitHub API, `actions: read`; no cloud credentials) and `ref: head_sha`. It outputs `deploy`; build and deploy jobs need it. A run is green only after Hosting, rules and smoke pass, so a partial failure is retried next time; a failed or untrusted CI run fails `scope` so it never becomes the base. Fail open: no green run yet (first run under a new workflow name), API error, or base not an ancestor -> deploy. Manual dispatch runs never count as green. Why not Cloud Run `GIT_SHA`: it is written before Hosting/rules/smoke, so a partial failure would never retry, and reading it needs GCP auth in `scope`. Why not `head^`: a cancelled or superseded run would lose its changes.

### R4 Path-filter test before deploys are enabled
1. `scripts/ci/path_filters_cases.json`: sample diffs (one per matrix row, plus `eval/README.md`, `docs/x.md`, `onolys/infra/prod/routes.yaml`, `uv.lock`) with expected flags. `scripts/ci/test_path_filters.cjs` loads the real filter file and matches with `micromatch` (`dot: true`, the matcher dorny uses). Runs in `repo-path-filters` on every PR, so a filter edit that misroutes fails.
2. `workflow_dispatch` inputs `dry_run` (default `true`) and `base` on both deploy workflows: runs `scope`, writes the decision to the job summary, never builds or authenticates. Run on the PR branch with sample SHAs before merge.
3. First merge: the move touches `onolys/**` and `eval/**`, so both deploy chains fire; that is the intended cutover test. After it, one `docs/**`-only PR must show both `scope` jobs `deploy=false`.

### R5 Import guard
`scripts/ci/check_import_direction.py` (stdlib only, job `repo-import-guard`). Fails if anything under `onolys/` references `eval/`:
- Python: `ast` over `onolys/**/*.py` (tests included); any `import`/`from` whose top-level module is an `eval/` package (names read from `eval/*/pyproject.toml`, i.e. `onolys_eval`, `onolys_eval_backend`).
- TypeScript/JS: regex on `import|export ... from`, `import()`, `require()` in `onolys/web/**/*.{ts,tsx,js,mjs,cjs}`; specifier resolving into `eval/` or starting `@eval`; `tsconfig*`/`vite.config*` aliases pointing into `eval/`.
- Build files: `onolys/**/Dockerfile` `COPY` of `eval/`, `onolys/**/pyproject.toml` deps on eval members.
Unit-tested with fixtures (violating and clean) beside the existing script tests (`onolys/api/tests/scripts/`). Not import-linter: it only sees installed packages, not TS or Dockerfiles.

### R6 jscpd (report-only)
`.jscpd.json` at root, `jscpd@4.0.5` via `npx` (5.x exists; 4.0.5 is old enough and pinned).
- `format`: python, typescript, tsx, javascript. `minLines` 10, `minTokens` 80 [RESOLVED: default - 10/80, tune on the merged tree (owner 2026-12-01)].
- `ignore`: `**/node_modules/**`, `**/dist/**`, `**/.venv/**`, `docs/**`, `**/datasets/**`, `**/fixtures/**`, `**/tests/**` (first report), `**/*.d.ts` (generated `schema.d.ts`/`report.d.ts`), `**/package-lock.json`, `uv.lock`, `**/openapi.json`, `**/generated/**`.
- No `threshold`, job never fails on duplicates (`repo-duplicates`). Output: console, `jscpd-report/jscpd-report.json` uploaded with `actions/upload-artifact` (14 days), and the markdown table appended to `$GITHUB_STEP_SUMMARY`. 06 sets `threshold` (and drops tests from ignore if wanted) to make it blocking; no workflow restructuring needed.

### R7 Link check, infra rules, required checks
- Link check: `lychee` (`lycheeverse/lychee-action`, offline, `--include-fragments`) over `docs/**/*.md`, root `*.md`, `onolys/**/README.md`, `eval/**/README.md`. Relative links and anchors only, no network flakiness. Excludes `docs/agent_files/**` (05: docs-rules exempt it; history holds old paths by design). Job `repo-docs-links`.
- Infra rule 1: every PR job under 5 min. `eval-backend-emulators` (~9.5 min) is split into parallel shards by test directory (2 or 3, measured) before merge. New jobs (guard, links, jscpd, filter test) are seconds to 2 min. `timeout-minutes: 5` stays on all. Nightly may exceed. Rule 2 (tests in CI): no change.
- Rule 1 job list for 05 to paste: `prod-engine, prod-api-unit, prod-api-emulator, prod-api-coverage, prod-api-rules, prod-api-image, prod-web, prod-web-e2e, prod-infra`; `eval-guards, eval-infra, eval-core, eval-backend, eval-backend-emulators (shards), eval-image, eval-web`; `repo-import-guard, repo-duplicates, repo-docs-links, repo-path-filters, repo-actionlint`.
- `required_gate.py` `JOB_FLAGS` renamed to match, and an eval equivalent (or one parametrised script) for `eval-required`.
- Required checks: not a deliverable (owner decision 2026-12-01; owner enables the ruleset later). Suggested check names then: `prod-required`, `eval-required`, `repo-required`.

### R8 Secrets / vars / WIF inventory
No GitHub secrets exist in either repo; everything is repository variables [verified: `gh secret list` empty]. `Onolys/onolys` already holds the eval set under an `EVAL_` prefix (seeded 2026-11-25/26); values match the old repo [verified].

| Eval workflow reads | Old repo var | `Onolys/onolys` | Status |
|---|---|---|---|
| project | `GCP_PROJECT` | `EVAL_GCP_PROJECT` | exists |
| WIF provider | `WIF_PROVIDER` | `EVAL_WIF_PROVIDER` | exists |
| deployer SA | `DEPLOYER_SA` | `EVAL_DEPLOYER_SA` | exists |
| hosting site | `HOSTING_SITE` | `EVAL_HOSTING_SITE` | exists |
| `VITE_FIREBASE_{API_KEY,AUTH_DOMAIN,APP_ID}` | same | `EVAL_VITE_FIREBASE_*` | exist |
| region | `GCP_REGION` | `GCP_REGION` (fallback `us-central1`) | absent, default used |
| GitHub environment `eval` | exists | absent (only `copilot`, `production`, `staging`) | **missing** |
Trap: `Onolys/onolys` already has an unprefixed `WIF_PROVIDER` that is prod's. `eval-deploy` must read only `EVAL_*` or it authenticates against the wrong pool.
WIF: attribute condition and principalSet in `eval/infra/isolated-environment` are pinned to repo `Onolys/onolys-eval` [verified]. [RESOLVED OPEN-3: gcloud IS installed at `/root/google-cloud-sdk/bin/gcloud` (not on PATH; call by full path or add to PATH), authenticated as the owner account, default project `onolys-staging`; pass `--project` explicitly for the eval project (`onolys-eval`). Implementing agents use it for logs, IAM, WIF checks and changes (owner 2026-12-01).]
Agent work (owner decision 2026-12-01; not owner steps), done with gcloud and gh before the first merged eval deploy: (1) WIF Terraform change in `eval/infra/isolated-environment` (`github_repository = "Onolys/onolys"`) plus apply, then confirm provider condition and SA binding; (2) create GitHub environment `eval` on `Onolys/onolys` (deployment branch `main` only) via `gh api`; (3) confirm `EVAL_*` vars, optionally add `GCP_REGION`; (4) run 03's agent steps (backfill, Firestore index, manifest re-upload); (5) set any other secrets/vars needed. Only a step `gh` cannot do (repo-admin UI) goes to the owner.

### R9 Catalog 503 debug (task in the eval deploy cutover; run via dev-bug)
Symptom: `GET /v1/datasets` (and `/v1/datasets/{id}`) -> 503 "Dataset catalog unavailable." The handlers catch every exception, so the cause is invisible.
Read-only findings so far (Cloud Run logs and bucket IAM not yet checked; use `/root/google-cloud-sdk/bin/gcloud`):
- `BlobStore.list_keys` exists in the deployed pin `b40cf8a8` [verified: `git show b40cf8a8:api/src/onolys_api/data/blobs.py:59`], so the #10 `Bucket`->`BlobStore` change is not an `AttributeError`.
- `eval.onolys.com` serves the SPA; `/v1/datasets` on that host returns the SPA HTML (200), so the API is on the Cloud Run URL, not the hosting origin. Logs must be read there.
Ranked suspects: (1) bucket manifest fails `DatasetManifest.model_validate` (schema drift from eval #10-#12; and, after 03, a required `endpoint` that old bucket manifests lack, which is the same 503); (2) runtime SA lacks `storage.objects.list/get` on the datasets bucket; (3) a prefix directory not matching `IDENTIFIER` (`catalog.py:17`) or a `dataset_id` != folder name (`read_dataset`, line 158), since one bad dataset fails the whole list today.
Required work: (a) `gcloud logging read` on `onolys-eval-backend-eval`, resource `cloud_run_revision`, around a request, to get the real exception; `gcloud storage ls gs://<datasets bucket>/datasets/` and `buckets get-iam-policy`; (b) fix the root cause (data, IAM via eval Terraform, or code); (c) log the real exception server-side in both handlers: `logger.exception("dataset catalog failed", extra={dataset_id})` (type, message, bucket key; no manifest body, no PHI). (d) Behaviour [RESOLVED OPEN-4: one broken dataset must not hide the list (owner 2026-12-01)]: `GET /v1/datasets` returns the good datasets plus an `errors` list of `{dataset_id, reason}` (short reason, no PHI), HTTP 200; the eval web shows the good datasets and an error banner at the top of the screen naming the failing datasets. `GET /v1/datasets/{id}` for a broken dataset returns an error (503 "Dataset catalog unavailable.") with the exception logged. The API response shape change (new `errors` field) touches eval web (types in `api.ts` plus the banner component), owned by 04's catalog task. (e) Regression tests: one bad manifest among good ones -> list returns the good ones plus an `errors` entry and a log record; detail endpoint on the bad one -> error and log record; web test for the banner. Order matters: the 03 manifest re-upload (03 agent step 3) precedes the first merged-repo eval deploy.

## Architecture
```
PR / push main
  .github/path-filters.yml  --dorny--> prod-ci / eval-ci / repo-checks (changes -> jobs -> *-required)
main push, CI green
  prod-ci ok -> prod-deploy-staging.scope (diff vs last green run of this workflow) -> build -> deploy
  eval-ci ok -> eval-deploy.scope        (diff vs last green run of this workflow) -> build -> deploy worker/backend/site/firestore
tag v* / dispatch -> prod-deploy-prod (resolve staging SHA, promote)
Docker: `docker build -f onolys/api/Dockerfile .` and `-f eval/backend/Dockerfile .` (context = root)
```
Dockerignore (01 open item 2, resolved): every image build in CI and deploy goes through BuildKit (`docker/setup-buildx-action` + `build-push-action` in staging, preview and eval deploys [verified]; `docker build` in `api-image` and `eval-image` jobs uses the runner's default BuildKit on ubuntu-latest, with `DOCKER_BUILDKIT=1` set explicitly in those two steps to be safe). BuildKit prefers `<Dockerfile>.dockerignore`, so two files stay: root `.dockerignore` (api) and `eval/backend/Dockerfile.dockerignore`. [RESOLVED OPEN-2: keep two; add a CI assertion that the eval image has no `onolys/web` or `docs` content.]

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | Routing | One `path-filters.yml`; `changes` job; gate job | `on.paths` per workflow | Skipped workflow leaves required check pending |
| 2 | Deploy gate | Diff vs head of last green run of the same workflow on main | `head^`; `github.event.before`; Cloud Run `GIT_SHA` | Cancelled runs keep their changes; partial failures retry; no cloud auth in `scope` |
| 3 | Shared checks | `repo-checks.yml` | Put in `prod-ci` | Guard/dup/links span both trees; deviates from prefix lock, flagged |
| 4 | Reusable deploy | One `_deploy-cloudrun.yml`, `environment` input | Keep two copies | No-duplicates rule 18; eval's is a subset |
| 5 | Root pyproject/uv.lock | Triggers both pipelines | Prod only | One lock; both images and test envs resolve from it |
| 6 | Path-filter test | micromatch case table + dry-run dispatch | Trust review | Misfire is a named risk |
| 7 | Import guard | stdlib script (Python AST + TS regex + Dockerfile) | import-linter | Covers TS and Docker, no install |
| 8 | Link check | lychee offline | markdown-link-check; custom script | Anchors, fast, no network |
| 9 | agent_files in link check | Excluded | Include | 05: history keeps old paths |
| 10 | Nightly / previews | Product-only | Eval nightly | Eval has none today; [DEFERRED] |
| 11 | Eval vars | `EVAL_*` repo vars; environment `eval` | Unprefixed | `WIF_PROVIDER` is already prod's |
| 12 | Old repos | Archive only after first green merged eval deploy | At merge | Locked brief |

## Manual steps (owner)
1. After first green `eval-deploy` from the merged repo: archive `Onolys/onolys-eval` and `onolys-common`; delete the old repo's vars.
2. Anything `gh`/`gcloud` cannot do (repo-admin UI only): agent records it, owner does it. WIF Terraform, GitHub environment `eval`, vars/secrets, 03's backfill/index/manifest re-upload and catalog root-cause fixes are agent work (R8, R9).

## Risks / Open Questions
- Misfire: eval change deploys prod or vice versa. Mitigation R4; `scope` fails open only to deploy the right target.
- Rolling back staging by re-running an old deploy run is sticky (the base stays at the newer green commit); roll back by dispatch instead.
- First merged deploy fires both chains and a failed WIF auth marks eval red; mitigated by step 1 before merge; recover with `workflow_dispatch`.
- [RESOLVED: default - 10/80, tests ignored, tune against the merged tree; 06 owns blocking (owner 2026-12-01)] jscpd `minLines`/`minTokens`/ignore of `tests`. Default: 10/80, tests ignored; tune against the merged tree; 06 owns blocking.
- [RESOLVED OPEN-3: gcloud available at `/root/google-cloud-sdk/bin/gcloud`, owner account, `--project` explicit (owner 2026-12-01)]; implementing agents verify WIF binding and Cloud Run state in task 1.
- [RESOLVED OPEN-4: list returns good datasets plus `errors`; web shows banner naming failing datasets; detail endpoint errors for a broken dataset (owner 2026-12-01)]
- [RESOLVED: default - split by test directory, measure; 2 shards if each under 5 min (owner 2026-12-01)] Eval emulator shard count. Default: split by test directory, measure; 2 if each shard under 5 min.
- [RESOLVED: default - whole-pipeline on any eval trigger; per-component gating stays [DEFERRED] (owner 2026-12-01)] `eval-deploy` is whole-pipeline (worker, backend, site, firestore) on any eval trigger. [DEFERRED] per-component gating.
- [RESOLVED: link-check scope] Excludes `docs/agent_files/**`.
- [RESOLVED: config files] `onolys/infra/{models,prices}.yaml` and `onolys/infra/staging/{routes,stt_providers}.yaml` are in the `eval` filter (03 OPEN-1, owner 2026-12-01).

## Acceptance Criteria
1. `ls .github/workflows` shows only `prod-*`, `eval-*`, `repo-checks.yml`, `_deploy-cloudrun.yml`; `actionlint` passes.
2. `test_path_filters.cjs` passes every matrix row; a deliberately wrong filter fails it.
3. Dry-run dispatch of both deploy workflows prints `deploy=false` for an `eval/`-only diff on staging and a `docs/`-only diff on both.
4. Import guard fails on a fixture with `onolys/api` importing `onolys_eval`, a TS import into `eval/`, and a Dockerfile `COPY eval`; passes on the tree.
5. `repo-duplicates` posts a report (artifact + summary) and exits 0 with duplicates present; `repo-docs-links` fails on a broken relative link and ignores `docs/agent_files/`.
6. Every PR job under 5 minutes, including all emulator shards.
7. After merge: first `eval-deploy` is green from `Onolys/onolys`; a later `docs/`-only commit deploys nothing.
8. `GET /v1/datasets` returns 200 on eval.onolys.com's backend; an induced bad manifest yields the good datasets plus an `errors` entry, logs the real exception (no manifest content), and the web shows the error banner; detail endpoint on the bad dataset errors; regression tests exist.
9. `check_import_direction`, jscpd and link-check names appear in 05's infra-rules rule 1 list.
