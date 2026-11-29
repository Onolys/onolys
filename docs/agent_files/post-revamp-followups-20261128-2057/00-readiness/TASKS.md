---
status: draft
summary: 12 tasks - green main (rerun, harden e2e helper if flake), Terraform plan/apply staging then prod, deploy main to staging then prod, record hosted gates, fix stale status text, 500-line guideline (onolys + eval copy).
date: 2026-11-29
---
# Tasks: 00 Readiness (green main, infra applied, prod = main)
Source of truth: [PRD.md](PRD.md). No new design: get CI green, apply the already-written Terraform, deploy the same main commit to staging and prod, and make docs say what is true. CI already runs tests on push and PR (`.github/workflows/ci.yml`), so no CI task. Builder rules: no legacy/backcompat; agents do every step except OA4 and OA5.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Rerun main CI, classify the e2e failure | none | todo |
| 2 | Harden the e2e upload helper (only if flake) | 1 | todo |
| 3 | Infra prechecks and plans (read-only) | none | todo |
| 4 | Staging apply, delete named DB, verify | 3 | todo |
| 5 | Prod apply, re-plan both envs empty | 4 | todo |
| 6 | Post-apply cleanup sweep | 5 | todo |
| 7 | Deploy main to staging, smoke | 2, 4 | todo |
| 8 | Deploy main to prod | 5, 7 | todo |
| 9 | Record hosted gates (06/08) and Nightly cause | 2, 7 | todo |
| 10 | Fix stale status text | 6, 8, 9 | todo |
| 11 | File-length guideline 300 -> 500 (onolys) | none | todo |
| 12 | File-length guideline 300 -> 500 (eval repo copy) | 11 | todo |

## Task 1 — Rerun main CI, classify the e2e failure
What it is / what it means: Main CI on `ab7ef40f` is red from one `web-e2e` test (`mobile.spec.cjs:33`). Decision 1: rerun once before touching code.
What changes at a high level: `gh run rerun` on main CI; record result. Green means flake (go to Task 2). Red again on the same test means a real regression: bisect against #88 and fix that first, before Tasks 4-9 proceed. No file changes.
Done when: the rerun outcome and run URL are recorded in the Task 11 evidence of 09 TASKS (or the notes for Task 9); classification (flake or regression) is stated; if regression, a failing test reproducing it exists before the fix.

## Task 2 — Harden the e2e upload helper (only if flake)
What it is / what it means: Decision 1: fix the single flaky helper instead of global retries, which would hide real failures like #86. Skip with a note if Task 1 found a real regression (fix that instead, test-first).
What changes at a high level: In `web/tests/e2e/helpers.cjs`, `uploadSession` waits for the `POST /v1/sessions` and `/audio/complete` responses before asserting the URL, and the URL timeout rises above 8 s. `retries` stays 0. One test-first commit on a small fix branch. Open an issue for the cause if Start is intermittently swallowed (mobile overlay or double-submit).
Done when: the mobile spec at `mobile.spec.cjs:33` and the helper-using specs pass in CI (not run locally, infra rule 2); main CI on HEAD is green with `required` passing (AC1); the issue link is recorded.

## Task 3 — Infra prechecks and plans (read-only)
What it is / what it means: Decisions 4 and R2: read live state before any write. Agent uses the ADC file with `infra/tf.sh`; only a permission-denied result escalates to OA5.
What changes at a high level: Test `tf.sh <env> init` and `plan` access for both envs. Read prod state for the provider secret and billing budget; inspect staging for the retired `state_identity`; run `identity-config.py --domains-only --dry-run`; check whether staging `(default)` Firestore exists. Collect live `git_sha`/`llm_*` into ignored `infra/<env>/live.tfvars`; run staging plan then prod plan. Accept only the expected set from 09 Task 10; anything else is recorded and the rest of the work continues.
Done when: both plan outputs are saved and compared to the 09 Task 10 expected list, deviations (if any) recorded, and the `(default)` DB existence answer is written down. No writes occurred (verified by plan-only commands).

## Task 4 — Staging apply, delete named DB, verify
What it is / what it means: 09 Task 11, staging half. If `(default)` is missing, this runs immediately before any further staging deploy (resolved risk 2).
What changes at a high level: Interactive `tf.sh staging apply` of the plan accepted in Task 3. Then explicitly delete the abandoned named `staging` Firestore DB (Terraform `ABANDON` leaves it live; owner already approved discarding data). Verify only `(default)` remains.
Done when: `tf.sh staging plan` reports no changes; Firestore listing for staging shows only `(default)` (AC3); the (default) DB has the expected indexes/TTL per plan output.

## Task 5 — Prod apply, re-plan both envs empty
What it is / what it means: 09 Task 11, prod half, gated on a good staging result.
What changes at a high level: Review a fresh `tf.sh prod plan` against the accepted set (identity provisioner replace, address moves, etc.), then interactive `tf.sh prod apply`. Re-plan both envs.
Done when: `tf.sh staging plan` and `tf.sh prod plan` both report no changes, outputs recorded as evidence (AC2); `tf.sh <env> validate` and `fmt -check` clean.

## Task 6 — Post-apply cleanup sweep
What it is / what it means: 09 Task 12 (R6). #88 already removed moved/removed blocks; this task confirms by grep instead of assuming, after apply.
What changes at a high level: Run the scoped AC1-7 acceptance sweep from PRD 09 with its exceptions (legit `google_firestore_database` declaration, rollback selection); confirm no `moved`/handover `removed {}` blocks and no `retired_authorized_domains`, `app_staging_site_id`, or `STAGING_VITE_FIREBASE_*` vars remain; keep `web/.firebaserc` `app-staging` (Decision 5). Do not run `terraform test` locally (Decision 6; CI `infra` job runs tftest after push).
Done when: sweep output with its exceptions is recorded (AC7); both plans still empty after any cleanup edit; CI `infra` job (tftest) is green if a cleanup commit was pushed.

## Task 7 — Deploy main to staging, smoke
What it is / what it means: Decision 3 and 4: staging gets main HEAD only after Terraform staging is applied and CI is green.
What changes at a high level: Green main CI triggers `deploy-staging` automatically (else `workflow_dispatch`). Run `check_config.sh --image`, check Firestore reads/writes and healthz `code_version`.
Done when: `deploy-staging` run is success on main HEAD; staging smoke job green; healthz `code_version` equals main HEAD sha; Firestore read/write check output recorded.

## Task 8 — Deploy main to prod
What it is / what it means: R4. `deploy-prod` with empty `sha`/`version` promotes the commit staging runs, which is now main HEAD (Decision 3). Needs OA4.
What changes at a high level: Agent checks if its `gh` token can approve via `pending_deployments`; otherwise dispatches `gh workflow run deploy-prod`, posts the run URL, and waits for the owner click (OA4).
Done when: `gh run list --workflow deploy-prod -L 1` success on main HEAD sha; smoke job green; new `prod-<date>.<n>` tag exists; prod healthz `code_version` equals main HEAD (AC4).

## Task 9 — Record hosted gates (06/08) and Nightly cause
What it is / what it means: R5. Gate evidence from a green main CI run, written into PRD 06 T9/T10 and PRD 08 T7/T11 TASKS rows.
What changes at a high level: Record outcomes with run URLs for `api-unit`, `api-emulator`, `api-rules`, `api-coverage`, `api-image`, `required`; hosted jobs under 5 min and the critical-path budget check; `web`/`web-e2e` under budget. Agent opens the light/dark screenshot artifacts of the green `web-e2e` run and records findings. Read the Nightly Firefox/WebKit failures (11-27, 11-29): fix only if the cause is the Task 2 helper, else record as DEFERRED with a link. 06 T10 `engine-v1` tag and the uv-subdir spike stay open (deferred).
Done when: each listed gate row has a run URL; the screenshot findings are written; `gh run list --workflow Nightly -L 1` is success, or the cause is recorded as DEFERRED with a link (AC5, AC6).

## Task 10 — Fix stale status text
What it is / what it means: R7. Docs-only correction so status text matches reality.
What changes at a high level: Revamp `README.md` status line to "Implemented and merged (#86, #88); see TASKS.md per PRD" with `status: implemented`; 09 TASKS frontmatter/summary and rows 10-12 to done with evidence links from Tasks 3-8; 06/08 TASKS hosted-gate rows per Task 9. No other doc edits.
Done when: `grep -n "Nothing implemented"` on the revamp README is empty; 09 TASKS rows 10-12 read `done` with links and frontmatter `status: implemented`; 06/08 rows reference run URLs (AC6). Docs-only, no test code.

## Task 11 — File-length guideline 300 -> 500 (onolys)
What it is / what it means: R8 and Decision 7. Owner decision (2026-11-29), in force from W1 for every later PRD.
What changes at a high level: In `docs/rules/coding-rules.md` rule 2, change "about 300 lines" to "about 500 lines" and "treat 300 as a hard limit" to "treat 500 as a hard limit". Still guidance only, no CI gate. Docs only.
Done when: `grep -n "300" docs/rules/coding-rules.md` is empty and `grep -n "500"` matches both rule 2 lines (AC8, onolys half).

## Task 12 — File-length guideline 300 -> 500 (eval repo copy)
What it is / what it means: This task touches a different repo: Onolys/onolys-eval (`/root/projects/onolys/onolys-eval`), a tiny docs-only PR. R8 and Decision 7.
What changes at a high level: Make the same two edits ("about 500 lines" and "treat 500 as a hard limit") in the eval repo's `docs/rules/coding-rules.md`, on its own branch, and open the PR through that repo's normal flow.
Done when: in the eval repo, `grep -n "300" docs/rules/coding-rules.md` is empty and both 500 lines are present; eval PR CI is green (AC8, eval half).

## Owner-only steps (not tasks)
- OA4: approve the `production` environment run of `deploy-prod` (Task 8), unless the agent's `gh` token may approve.
- OA5: fallback only; GCP credentials or apply if ADC gets permission denied in Task 3.
