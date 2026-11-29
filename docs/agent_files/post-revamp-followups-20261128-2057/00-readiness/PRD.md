---
status: approved
summary: Make onolys main green (web-e2e flake), finish PRD 09 Tasks 10-12 (Terraform plan/apply staging then prod), deploy main to prod, record PRD 06/08 hosted gates, fix stale revamp status text.
date: 2026-11-29
---
# PRD: 00 Readiness (green main, infra applied, prod = main)

Repo/branch: Onolys/onolys, `docs/post-revamp-followups` for docs; one small fix branch only if the e2e flake needs a test fix · Depends on: nothing (Wave 1) · Owns: `.github/workflows/*.yml` (touch only if needed), `infra/` (apply only, no new design), `web/tests/e2e/helpers.cjs` (flake fix only), `docs/rules/coding-rules.md` (line-length guideline only) and its hand copy in onolys-eval `docs/rules/coding-rules.md`, revamp docs (`docs/agent_files/refactor-revamp-20261128-0102/{README.md,09-infra-per-env/TASKS.md,06-*/TASKS.md,08-*/TASKS.md}`)

## Instructions for builders
- No legacy or backward compatibility: no one uses the services yet. Do not write migrations, aliases, dual-read/dual-write, shims, old-name fallbacks, or phased rollouts kept only for compatibility; hard-cut, delete old data/names, redeploy (coding rule 16).
- Agents do every step they can themselves (code, tests, Terraform plan/apply, gh variable/secret moves, deploys, cloud cleanup). Only steps listed in [owner-actions.md](../owner-actions.md) are for the owner.
- Follow docs/rules/*.md (coding, design for UI, infra for CI/tests, core-rules once SP01 lands); file-length guideline is 500 lines.

## Blocked on
Not blocked - can start now. (Only OA4 click for the prod deploy and OA5 if ADC fails; see owner-actions.md.)

## TL;DR
Main is not release-ready: CI on `ab7ef40f` (#90) is red from one `web-e2e` test, prod runs `d93f7b48` (#87), and PRD 09's live work (Tasks 10-12) was never done. SP00 gets main green, applies Terraform to staging then prod with plan gates, redeploys staging and prod to the same main commit, and closes stale status text. SP01 may build in parallel; it may not merge until Acceptance Criteria 1-6 hold. SP00 also lands the 300 -> 500 line file-length guideline (R8) so it is in force from W1.

## Problem
| Gap | Evidence |
|---|---|
| main CI red | [verified: `gh run view 46294275465` -> `required` fails only on `web-e2e`; 103 passed, 1 failed: `web/tests/e2e/mobile.spec.cjs:33` stuck on `/sessions/new` after Start, `helpers.cjs:145`, 8 s timeout] |
| Because CI is red, `deploy-staging` was skipped for #90 | [verified: `gh run list --branch main`: deploy-staging runs 46294319737, 46294748802 `skipped`]. Staging last deployed #88 (`6d81bbb1`); prod last deployed #87 (`d93f7b48`, run 46236514513, tag `prod-2026-11-29.1`) |
| PRD 09 live work undone | [verified: 09 TASKS.md rows 10-12 `todo`; Terraform never applied to either env] |
| Staging already deployed #88 (`FIRESTORE_DATABASE` removed from app) without the Task 11 hold being honoured | [verified: deploy-staging run 46286982042 success at 16:58, 09 TASKS Task 11 "hold" text]. Whether staging `(default)` DB exists is unknown: no live read was done |
| Stale status text | [verified: revamp `README.md` line 8 "Nothing implemented"; 09 TASKS frontmatter `status: in-progress`; 06/08 TASKS `status: draft` with "hosted ... pending"] |

## Goals / Non-Goals
**Goals:** green main CI; staging and prod both on the same main commit; `terraform plan` empty for both envs after apply; moved-block/handover cleanup finished; hosted gates for PRD 06/08 recorded with run links; docs say what is true.
**Non-goals:** PR #76 (Terraform plan on PRs + apply in deploy pipelines) and #72 (prod release-tag token): both stale drafts from 2026-11-26 on a pre-revamp workflow layout (#76 `UNKNOWN` mergeable, touches `deploy-eval.yml` which no longer exists here); out of scope, listed as risks. No new infra design, no eval-repo work, no WIF/IAM convergence, no `deployer_staging` move off deploy-prod `resolve`.

## Requirements
**R1 web-e2e (main CI)**
- Evidence so far (flake, not proven): same code passed on PR run `46294209669` and main run `46286581017` (#88); `retries: 0`, 3 CI workers [verified: `web/tests/e2e/playwright.config.cjs:14-15`]; the failing test is the only user of `uploadSession` on the iPhone 13 profile plus a 10-min mp3 upload; interleaved server logs show Start POSTs returning 202 for other tests, so no attributable server error.
- Earlier red #86 was a different, real failure (api-image startup `ROUTES_FILE`, signup e2e) fixed by #87 [verified: `git show d93f7b48`].
- Step 1: `gh run rerun` main CI once. Green => classify as flake. Red again on the same test => treat as real regression, bisect against #88.
- Step 2 (if flake): harden the helper, no global retries (hides real failures): in `uploadSession` wait for the `POST /v1/sessions` response and the `/audio/complete` response before the URL assertion, and raise the URL timeout above 8 s. One test-first commit; also open an issue for the cause if Start is intermittently swallowed (mobile overlay/double-submit).
- Nightly `browser-matrix (firefox|webkit)` failed 2026-11-27 and 2026-11-29, passed 2026-11-28 [verified: `gh run list --workflow Nightly`]. Cause not yet read; log it under hosted gates (R5), fix only if it is the same helper.

**R2 PRD 09 Task 10 (gates), read-only first**
- Run with `infra/tf.sh <env>`; credentials: ADC file exists on this machine, `gcloud` CLI does not [verified: `~/.config/gcloud/application_default_credentials.json`, `which gcloud` empty]. If ADC cannot reach both state buckets, that is the one owner-only blocker (OA5).
- Precheck (no writes): read prod state for `google_secret_manager_secret.provider` and `google_billing_budget.monthly`; inspect staging for the retired `state_identity`; run `identity-config.py --domains-only --dry-run`; check whether staging `(default)` Firestore DB already exists (staging deployed #88 without the setting).
- Collect live `git_sha`/`llm_*` into ignored `infra/<env>/live.tfvars`; `tf.sh staging plan`, then `tf.sh prod plan`. Accept only the expected set from 09 Task 10 (staging named DB + indexes/TTL -> `(default)`, four IAM conditions retarget, Cloud Run DB env removed, `email_rate_ttl` destroyed, prod identity provisioner replace, staging provisioner add, pure address moves). Anything else: stop, record, continue other work.

**R3 PRD 09 Task 11 (apply)**
- Staging apply, then verify, then prod apply (plain interactive `tf.sh <env> apply`; saved plans unsupported). Delete the abandoned named `staging` DB explicitly (Terraform `ABANDON` leaves it live; owner already approved discarding the data) and verify only `(default)` remains.
- Re-plan both envs: empty. Deploy staging at main (R4), check `check_config.sh --image`, Firestore reads/writes, healthz `code_version`.

**R4 Deploy to prod**
- `ab7ef40f` never reached staging (deploy-staging skipped on red CI) and `deploy-prod` with empty `sha` promotes "the commit staging api runs now" [verified: `deploy-prod.yml:30`]. Order: green CI on main HEAD -> `deploy-staging` runs automatically (or `workflow_dispatch`) -> staging smoke green -> `gh workflow run deploy-prod` with empty `sha`/`version`.
- The `production` environment needs a required-reviewer approval: owner click OA4 (agent first checks whether its `gh` token may approve via `pending_deployments`).
- Post-deploy: smoke job green, new `prod-<date>.<n>` tag, prod healthz `code_version` = main HEAD sha.

**R5 Hosted gates (PRD 06 T9/T10, PRD 08 T7/T11)**
Record in each TASKS.md, with run links, from a green main CI run: `api-unit`, `api-emulator`, `api-rules`, `api-coverage`, `api-image`, `required` outcomes; each hosted job under 5 min and critical path budget (`required` step prints the budget check); `web`/`web-e2e` under budget; one green Nightly incl. Firefox/WebKit. 08 visual screenshot review: the agent opens the light/dark screenshot artifacts of the green `web-e2e` run and records its findings (no owner glance). Out of agent reach, stay open: 06 post-merge uv git-subdir spike report. 06 T10 `engine-v1` tag: not done here (SP05 pins by SHA per eval repo; see Risks).

**R6 PRD 09 Task 12 (cleanup)**
- Already done by #88 [verified: `git ls-files | grep moved` empty; `grep 'removed {' infra` empty; `retired_authorized_domains`/`app_staging_site_id` absent from `infra/`; `STAGING_VITE_FIREBASE_*` repo vars absent, only `STAGING_VITE_CONTACT_EMAIL` kept]. Still open: grep-confirm (not assume) after apply; `web/.firebaserc` `app-staging` is a live deploy target used by `deploy-staging.yml:279` and `pr-preview.yml:179`, so it stays; run the acceptance sweep AC1-7 with scoped exceptions (legit `google_firestore_database` declaration, rollback selection); both plans empty after cleanup. `terraform test` (tftest) runs in the CI `infra` job after push; locally run only `plan`/`validate`/`fmt` (infra rule 2).

**R7 Stale text:** revamp `README.md` status line to "Implemented and merged (#86, #88); see TASKS.md per PRD" and `status: implemented`; 09 TASKS frontmatter/summary and rows 10-12 to done with evidence links; 06/08 TASKS hosted-gate rows to done/with links. Docs only; no other doc edits.

**R8 File-length guideline 300 -> 500 (owner decision 2026-11-29; moved here from 06a R13 so it is in force from W1).** In onolys `docs/rules/coding-rules.md` rule 2 (lines 16-17) change "about 300 lines" to "about 500 lines" and the "Don't: treat 300 as a hard limit" line to "treat 500 as a hard limit" (still guidance only, no CI gate); make the same two edits in `onolys-eval/docs/rules/coding-rules.md` (tiny docs-only eval PR). Docs only, no tests.

## Architecture
No new design. Sequence:
```
e2e fix/rerun -> main green -> [infra: prechecks -> plan staging -> apply staging -> delete named DB -> plan prod -> apply prod -> re-plan both empty]
              -> deploy-staging (auto) -> smoke -> deploy-prod (owner approves) -> hosted-gate + status docs
```
Infra apply may run in parallel with the e2e fix (different files); the staging deploy waits on both.

## Decisions
| # | Decision | Choice | Alternatives considered | Why |
|---|---|---|---|---|
| 1 | web-e2e flake handling | Rerun once, then harden the helper if green | `retries: 1` globally; skip the test | Global retries hide real regressions (#86 was real); one test is unattributable without a repro |
| 2 | PR #76 / #72 | Out of scope, risks | Merge/rebase them now | Both pre-revamp drafts; #76 reshapes deploy pipelines mid-release |
| 3 | Deploy path | Green main -> staging auto -> deploy-prod default sha | Promote `6d81bbb1` (#88) as is | #88 differs from main only by docs (#89/#90), but promoting a non-HEAD sha leaves prod != main; the CI cost is one rerun |
| 4 | Order | Terraform staging before the staging deploy of main | Deploy first | 09 Task 11 hold; app no longer sets `FIRESTORE_DATABASE` |
| 5 | `app-staging` in `web/.firebaserc` | Keep | Delete in Task 12 | It is the hosting target both staging workflows use |
| 6 | tftest | CI `infra` job after push; local plan/validate/fmt only | Run `terraform test` locally | infra rule 2 |
| 7 | 500-line rule | Lands here (R8) | Stay in 06a | In force from W1 so every later PRD (voice merge, splitter, etc.) builds under it |

## Manual steps
See [owner-actions.md](../owner-actions.md): OA4 (approve `production` deploy-prod run), OA5 (only if agent ADC fails).

## Risks / Open Questions
- [RESOLVED: default - rerun; if it fails twice, bisect and treat as regression before anything else] Is the failing mobile test a flake?
- [RESOLVED: default - read state first; if `(default)` is missing, apply staging immediately before any further deploy] Staging `(default)` Firestore existence and live state drift.
- [RESOLVED: default - read logs in R5; fix if cheap, else record as known and DEFERRED] Nightly Firefox/WebKit failures 11-27, 11-29.
- [RESOLVED: default - test with `tf.sh staging init` and `plan`; escalate via OA5 only on permission denied] Agent GCP access.
- [DEFERRED] PR #76 and #72 (stale drafts); close or rebase after SP00.
- [DEFERRED] `engine-v1` tag (06 T10) and 06 post-merge uv-subdir spike: eval pins engine/api by SHA in `pyproject.toml`, so SP05 is not blocked.
- [DEFERRED] deploy-prod `resolve` still uses `DEPLOYER_STAGING_SA`; WIF/IAM convergence; `git_sha`/`llm_*` Terraform ownership (all listed in 09 PRD).
- [RESOLVED: grep of `infra/`] moved blocks and handover `removed {}` blocks are already gone (#88).

## Acceptance Criteria
1. `gh run list --branch main --workflow CI -L 1` = success on HEAD; `required` job green; touched e2e helper has a test-first commit if changed.
2. `infra/tf.sh staging plan` and `infra/tf.sh prod plan` both report no changes; recorded in 09 TASKS Task 11 evidence.
3. Staging Firestore lists only `(default)`; named `staging` DB absent.
4. `gh run list --workflow deploy-prod -L 1` success on main HEAD sha; prod healthz `code_version` equals main HEAD; new `prod-*` tag exists.
5. `gh run list --workflow Nightly -L 1` success (or Firefox/WebKit cause recorded as DEFERRED with a link).
6. 06/08 TASKS hosted-gate rows reference run URLs; revamp README no longer says "Nothing implemented"; 09 TASKS rows 10-12 `done` with frontmatter `status: implemented`.
7. Scoped acceptance grep (AC1-7 of PRD 09) recorded with its exceptions.
8. `grep -n "300" docs/rules/coding-rules.md` empty (rule 2, both the "300 lines" and "treat 300 as a hard limit" lines) and "500 lines" / "treat 500 as a hard limit" present in both onolys and onolys-eval copies.
