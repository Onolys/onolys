---
status: draft
summary: Twelve tasks - path filters and case test, prod and eval workflow ports, repo-checks, cloud cutover prep, catalog 503 root cause and errors list plus banner, pre-merge live steps and dry run, post-merge deploy verification.
date: 2026-12-01
---
# Tasks: 04 CI/deploy split
Source of truth: docs/agent_files/docs-repo-merge-20261130-2045/04-ci-deploy/PRD.md. Rebuilds `.github/**` for the merged repo (`prod-*`, `eval-*`, `repo-checks.yml`, one `_deploy-cloudrun.yml`), one `path-filters.yml`, guards, eval deploy identity cutover and the catalog 503 fix. Needs 01 (layout), 02 (shared web UI), 03 (config in `onolys/infra`, manifest `endpoint`). Rule text is 05; jscpd blocking and required checks/ruleset are not deliverables here. All of it lands in PR 1. Cloud steps use `/root/google-cloud-sdk/bin/gcloud` (pass `--project`) and `gh`; they are agent work, not owner steps. Each workflow is checked with actionlint.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | `path-filters.yml` and case-table test | 01 | done |
| 2 | Prod workflows and merged `_deploy-cloudrun.yml` | 1 | done |
| 3 | Eval workflows, shards, scope gate | 1, 2, 02, 03 | done |
| 4 | `repo-checks`: import guard, jscpd, links, actionlint | 1, 01, 02, 03 | done |
| 5 | Cloud cutover prep: WIF Terraform, env `eval`, vars | 3 | done (code; live steps in cutover-runbook.md, deferred) |
| 6 | Catalog 503 root cause (dev-bug) | 01 | done |
| 7 | Catalog backend: errors list, logging, tests | 6, 03 | done |
| 8 | Eval web error banner | 7, 02, 03 | done |
| 9 | Pre-merge live steps and dry-run verification | 3, 4, 5, 7, 8 | deferred (live; owner said no live runs) |
| 10 | Merge PR 1 and first deploy watch (post-merge) | 9 | deferred (post-merge) |
| 11 | Post-merge no-op deploy check and cutover record (post-merge) | 10 | deferred (post-merge) |
| 12 | Final acceptance walk | 1-11 | deferred (post-merge; pre-merge parts covered by reviews) |

## Task 1 — path-filters.yml and case-table test
What it is / what it means: One file decides what each change touches, for CI on PRs and the deploy gate on main (PRD R2, R3, R4.1, Decisions 1, 6).
What changes at a high level: Write the failing test first: `scripts/ci/path_filters_cases.json` (one sample diff per matrix row, plus `eval/README.md`, `docs/x.md`, `onolys/infra/prod/routes.yaml`, `uv.lock`) and `scripts/ci/test_path_filters.cjs` loading the real filter with `micromatch` (`dot: true`). Then `.github/path-filters.yml`: flags `prod`, `eval`, `docs`, plus re-rooted per-package flags; the four `onolys/infra` config files, root `pyproject.toml`, `uv.lock`, `scripts/ci/**`, actions and `_deploy-cloudrun.yml` route to both.
Done when: The test passes for every matrix row. Breaking one pattern on purpose makes it fail (AC 2).

## Task 2 — Prod workflows and merged deploy workflow
What it is / what it means: Product pipeline renamed and gated for the merged tree (PRD R1, R2, R3, Decision 4).
What changes at a high level: Rename to `prod-ci` (jobs `prod-*`, `changes` job, `prod-required` always-pass gate, main-push concurrency `cancel-in-progress: false`), `prod-deploy-staging` (`workflows: [prod-ci]`, `scope` (via `_deploy-scope.yml`) diffing against the last green run of the workflow on main, fail open), `prod-deploy-prod` (rename only), `prod-nightly`, `prod-pr-preview(-cleanup)` (paths re-rooted, never `eval/**`). One `_deploy-cloudrun.yml` with input `environment`. Rename `required_gate.py` `JOB_FLAGS` and update its tests. Build paths use root context; `setup-emulators` firebase path to `onolys/firebase`. Both deploy workflows get `workflow_dispatch` `dry_run` (default true) and `base`; dry run only writes the scope decision to the summary.
Done when: actionlint passes. Gate script tests pass. A dry run on the branch prints the scope decision without building or authenticating.

## Task 3 — Eval workflows, shards, scope gate
What it is / what it means: Eval pipeline copied from onolys-eval and wired to the root layout (PRD R1, R7, R8, Decision 11).
What changes at a high level: `eval-ci` (jobs `eval-*`, `guards` becomes `eval-guards`, `eval-required`) and `eval-deploy` (`workflows: [eval-ci]`, `scope` gate, whole-pipeline deploy, `--config eval/firebase.json`, `environment: eval`, reads only `EVAL_*` vars, never the unprefixed `WIF_PROVIDER`). Eval scripts to `eval/scripts/ci` stay. Shard `eval-backend-emulators` by test directory, measured (2 shards if each under 5 min). Image builds use BuildKit (`DOCKER_BUILDKIT=1` in image jobs); add the CI assertion that the eval image has no `onolys/web` or `docs` content.
Done when: actionlint passes. Each shard runs under 5 minutes on a branch CI run (AC 6). The assertion fails on a deliberately bad copy. `grep` shows no unprefixed var read in eval workflows.

## Task 4 — repo-checks: guards and reports
What it is / what it means: Shared checks spanning both trees (PRD R5, R6, R7, Decision 3, 7, 8). Names feed 05's infra rule 1 list.
What changes at a high level: `repo-checks.yml` with `repo-import-guard`, `repo-duplicates`, `repo-docs-links`, `repo-path-filters` (runs Task 1's test), `repo-actionlint`, `repo-required`. Write `scripts/ci/check_import_direction.py` (stdlib: Python AST, TS/JS regex plus alias check, Dockerfile COPY, pyproject deps) with violating and clean fixture tests first, beside the existing script tests. `.jscpd.json` (`jscpd@4.0.5`, 10/80, ignores per PRD, no threshold) with artifact and step summary. lychee offline over the listed globs, excluding `docs/agent_files/**`.
Done when: Guard tests fail on fixtures (api importing `onolys_eval`, TS import into `eval/`, Dockerfile `COPY eval`) and pass on the tree. `repo-duplicates` exits 0 with duplicates present and uploads the report. A broken relative link fails `repo-docs-links`; `docs/agent_files` is ignored (AC 4, 5). All jobs under 5 minutes.

## Task 5 — Cloud cutover prep
What it is / what it means: Eval's deploy identity must accept `Onolys/onolys` before any deploy from it (PRD R8 agent steps 1, 2, 3, 5).
What changes at a high level: Change `eval/infra/isolated-environment` (`github_repository = "Onolys/onolys"`, attribute condition and principalSet) and apply to project `onolys-eval`. Create GitHub environment `eval` on `Onolys/onolys` via `gh api`, deployment branch `main` only. Confirm the `EVAL_*` vars; optionally add `GCP_REGION`. Do not touch required checks or rulesets.
Done when: `gcloud iam workload-identity-pools providers describe` shows the new repo in the condition; the SA binding shows the new principalSet; `gh api` shows environment `eval` with a main-only policy; `gh variable list` shows every `EVAL_*` var the workflows read. Terraform change is committed in the PR.

## Task 6 — Catalog 503 root cause
What it is / what it means: Reproduce and find the real cause of "Dataset catalog unavailable." before fixing (PRD R9, via dev-bug).
What changes at a high level: Read Cloud Run logs for `onolys-eval-backend-eval` (`gcloud logging read`, resource `cloud_run_revision`) around a request to the Cloud Run URL (not the hosting origin). List the datasets bucket and its IAM policy. Check ranked suspects: manifest validation, runtime SA storage rights, bad prefix or `dataset_id` mismatch. Fix IAM through eval Terraform, or data, as the evidence says; code-side fixes go to Task 7.
Done when: The actual exception and its cause are recorded with log evidence in the handoff. The cause is fixed or assigned to Task 7 or 03 Task 5 with the reason.

## Task 7 — Catalog backend: errors list and logging
What it is / what it means: One broken dataset must not hide the list (PRD R9 c, d, e; owner decision 2026-12-01).
What changes at a high level: Tests first, in the eval backend catalog tests. `GET /v1/datasets` returns good datasets plus `errors: [{dataset_id, reason}]` (short reason, no PHI), HTTP 200. `GET /v1/datasets/{id}` for a broken dataset returns 503 "Dataset catalog unavailable." Both handlers log `logger.exception("dataset catalog failed", extra={dataset_id})` with type, message, key; no manifest body. Update `backend-api.md` for the new field.
Done when: Tests: one bad manifest among good ones gives good list plus an `errors` entry and a log record; detail on the bad one errors with a log record; log has no manifest content. Backend catalog tests pass.

## Task 8 — Eval web error banner
What it is / what it means: Eval web shows good datasets and a top-of-screen banner naming the failing ones (PRD R9 d, e).
What changes at a high level: Add `errors` to the datasets type in `eval/web/src/api.ts`; a banner component at the top of the app naming failing `dataset_id`s, rendered only when `errors` is non-empty. Follow design rules and the shared `@ds` components. Touch only these lines in files shared with 03.
Done when: Vitest: banner absent with no errors, present and naming datasets with errors, good datasets still render. `npm run typecheck` and `npm test` pass in `eval/web`.

## Task 9 — Pre-merge live steps and dry-run verification
What it is / what it means: Everything the first merged eval deploy depends on, done before merge (PRD R4.2, R8 step 4, R9 order note, Risks). This task sequences; 03 Task 5 owns the commands.
What changes at a high level: Execute 03 Task 5 (backfill, Firestore index, manifest re-upload) against `onolys-eval`, with the committed code from the branch. Run dry-run dispatches of both deploy workflows on the PR branch with sample SHAs. Confirm CI is green on the branch.
Done when: Backfill query shows zero runs without `endpoint`; index state READY; bucket manifests carry `endpoint`; deployed `GET /v1/datasets` returns 200 on the Cloud Run URL. Dry runs print `deploy=false` for an `eval/`-only diff on staging and a `docs/`-only diff on both (AC 3). Results recorded.

## Task 10 — Merge PR 1 and watch first deploys (post-merge)
What it is / what it means: The move touches `onolys/**` and `eval/**`, so both chains fire; this is the intended cutover test (PRD R4.3, AC 7). Merging is the owner's action via dev-ship; this task starts after it.
What changes at a high level: Watch `prod-ci`, `eval-ci`, `prod-deploy-staging`, `eval-deploy` on main with `gh run`. On failed WIF auth, re-check Task 5 and recover with `workflow_dispatch`. Confirm the Cloud Run revisions report the merged `GIT_SHA`.
Done when: First `eval-deploy` from `Onolys/onolys` is green; staging deploy is green; eval and staging Cloud Run `GIT_SHA` equal the merge SHA; `GET /v1/datasets` on the eval backend returns 200 (AC 7, 8).

## Task 11 — No-op deploy check and cutover record (post-merge)
What it is / what it means: Proves the gate works on main and records what remains for the owner (PRD R4.3, Manual steps, Decision 12).
What changes at a high level: Land one `docs/**`-only change and confirm both `scope` jobs give `deploy=false`. Record in the handoff the owner-only steps: archive `Onolys/onolys-eval` and `onolys-common`, delete old repo vars, after the green eval deploy. Record any step needing repo-admin UI.
Done when: Both deploy workflows show `deploy=false` for the docs-only commit; no new Cloud Run revision. The owner list is written.

## Task 12 — Final acceptance walk
What it is / what it means: Walk PRD acceptance criteria 1-9.
What changes at a high level: No new code; fix gaps. Check `ls .github/workflows` names, actionlint, path-filter test, guard fixtures, job timings, and that the job names list is handed to 05 (check names for rule 1: guard, jscpd, links).
Done when: Every criterion is met or its gap is listed as a follow-up for 05 or 06, with evidence.

## Post-merge note
Tasks 10, 11 and (the post-merge parts of) 12 run after PR 1 merges. Tasks 1-9 run before merge; Task 5 and 9's cloud steps must finish before the merge so the first eval deploy can authenticate.
