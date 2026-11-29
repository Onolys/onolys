---
status: implemented
summary: All tasks done. Tasks 1-9 and 13 verified locally; Tasks 10-12 (state checks, staging then prod apply, empty re-plans, cleanup sweep) done with evidence in 00-readiness evidence.md and CI/deploy runs.
date: 2026-11-29
---
# Tasks: 09 Infra per environment

Source of truth: /root/projects/onolys/onolys/.worktrees/refactor/revamp/docs/agent_files/refactor-revamp-20261128-0102/09-infra-per-env/PRD.md. Runs last (01 → 03 → 04 → 06 → 07/08 → 09; 02 supplies the Auth emulator block in `api/firebase.json`; 06 and 08 are consumers of it, and Task 1 repoints all their `--config api/firebase.json` commands to `firebase/firebase.json`; the eval repo has its own `firebase.json` and is untouched). One commit per task; after each batch run `terraform validate/test`, impacted pytest, `actionlint`, `check_config.sh`. CI applies nothing; only the agent applies (Tasks 10-11). Firebase: one `(default)` Firestore entry (owner D-B), `--config firebase/firebase.json` resolves rules/indexes beside the config, env chosen by `--project`. Full suite runs only in dev-ship.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Move Firebase config to `firebase/`; repoint emulator and deploy commands (R6) | none | done |
| 2 | Move runtime YAML to `infra/<env>/`; Dockerfile, dockerignore, loader/test paths, `check_config.sh` (R5) | none | done |
| 3 | Module cleanup: drop eval-tool inputs and resources (R4) | none | done |
| 13 | Firestore `(default)` DB in staging, drop `FIRESTORE_DATABASE`/`VITE_FIRESTORE_DATABASE`, drop `email_rate_ttl` (R6b, R6c) | 3 | done |
| 4 | Derive the address table and env-difference inventory (R2, R3) | 3 | done |
| 5 | Merge into one root with env folders and `tf.sh` (R1, R2) | 3, 4, 13 | done |
| 6 | `moved` blocks, `identity-config.py` cleanup, staging identity provisioner (R3, O4) | 5 | done |
| 7 | `terraform test`: merge isolation tests, port 3 security checks (R7) | 5 | done |
| 8 | Script and test pruning; delete bootstrap, install-tools, examples (R7) | 7 | done |
| 9 | Infra CI job and path filters (R8) | 1, 2, 7, 8 | done |
| 10 | Pre-apply state checks and plan gate, staging then prod (Manual steps 1-3) | 6, 9 | done; [evidence](../../post-revamp-followups-20261128-2057/00-readiness/evidence.md) Task 3, [CI run](https://github.com/Onolys/onolys/actions/runs/46311752252) |
| 11 | Apply staging then prod; second plan empty; deploy-staging check (steps 4-5) | 10 | done; [evidence](../../post-revamp-followups-20261128-2057/00-readiness/evidence.md) Task 4/5/7/8, [deploy-staging](https://github.com/Onolys/onolys/actions/runs/46312137997), [deploy-prod](https://github.com/Onolys/onolys/actions/runs/46312850078) |
| 12 | Follow-up: delete moved blocks and hand-over leftovers; acceptance sweep (R3, R9, AC1-7) | 11 | done; [evidence](../../post-revamp-followups-20261128-2057/00-readiness/evidence.md) Task 6 |

## Task 1 — Firebase config to `firebase/`
What it is / what it means: Firebase config is in six places with two emulator ports; it becomes one folder and one config (PRD R6, D9-D11, owner D-B).
What changes at a high level: `git mv` `firestore.rules`, `api/firestore.indexes.json`, `firestore-rules-test/` into `firebase/` (rules-test, default port 8080). Write one `firebase/firebase.json`: exactly ONE `firestore` entry in object form (`rules` + `indexes`, no `database` key), emulators Firestore 8080 + Auth 9099 (carrying 02's Auth block), ui off. Delete root `firebase.json`, `.firebaserc`, `api/firebase.json`. Repoint every `--config` in CI `api-emulator`, `api-rules` (rules test port 8081 to 8080), `nightly.yml`, `deploy-prod`, `deploy-staging` (`--only firestore --project <env project>`, no database id), and every other consumer of `api/firebase.json` (08's `web`/`web-e2e` jobs, `web/package.json` `test`, 06's `dev.sh` `FIREBASE_CONFIG` default, 08's `setup-emulators` action); update `.dockerignore` and path filters to `firebase/`.
Done when: `firebase emulators:exec --config firebase/firebase.json --only firestore,auth` runs the api emulator tests and `rules-test` green (rules auto-load, one firestore entry); `actionlint` clean; grep for `api/firebase.json|firestore-rules-test` outside `docs/` is 0.

## Task 2 — Runtime YAML into env folders
What it is / what it means: Per-env YAML sits far from its tfvars; it moves next to them while the image keeps `/app/config/<env>/` so no Cloud Run env var changes (R5, D6-D8).
What changes at a high level: `git mv` `config/{prod,staging}/*.yaml` to `infra/{prod,staging}/` (04 owns `routes.yaml` content; only move it) and `config/models.yaml` to `infra/models.yaml`; delete `config/`. `api/Dockerfile` COPY lines read from `infra/` into the unchanged image paths; `.dockerignore` re-includes `infra/models.yaml` and `infra/*/*.yaml`. Repoint dev/test default paths (`models.py`, `probe_llm.py`, ~12 tests) to `infra/<env>/...` through one helper per package. `check_config.sh` checks the new repo paths and the unchanged image paths, adding `voice_providers.yaml`.
Done when: `check_config.sh` and `check_config.sh --image` pass; impacted api/engine pytest pass; `git grep -nE "config/(prod|staging|models)"` outside `docs/` and `/app/config/` is 0.

## Task 3 — Module cleanup
What it is / what it means: `modules/environment` still carries eval-tool gates that prod/staging never set (R4).
What changes at a high level: Remove `eval_mode`, `eval_backend_enabled`, `eval_cors_origins`, `datasets_bucket`, `eval_max_per_provider`, `eval_owner_uid`, `runtime_env`, `public_api_enabled`, the eval service and its allowlist secret, plus `max_active_runs` and `speech_object_prefix` if only eval set them. Keep `eval_cap_day` (product daily cap). `ENV` becomes `var.env`. Update module callers and module tests accordingly.
Done when: `terraform validate` passes in the then-existing roots; the plan for prod and staging shows no Cloud Run env diff from these removals (offline: module `terraform test` passes with remaining runs); grep for the removed names in `infra/` is 0 except `eval_cap_day`.

## Task 13 — Firestore `(default)` and `email_rate_ttl` removal
What it is / what it means: Every env uses the `(default)` Firestore database of its own project, and the retired email limiter's TTL policy goes (R6b owner D-B, R6c owner, O3).
What changes at a high level: In the module, `google_firestore_database.db` becomes `(default)` and `var.database_id` goes (prod already `(default)`: no-op; staging plan replaces the named `staging` DB and dependent indexes; no export or migration, owner-approved). Remove `FIRESTORE_DATABASE` from `services.tf`/`voice.tf` and `VITE_FIRESTORE_DATABASE` from `deploy-staging.yml`, `pr-preview.yml`, `deploy-prod.yml`, `infra/identity.tf` and its test. Delete `google_firestore_field.email_rate_ttl` and its comment; `worker_auth_email` IAM and Resend wiring stay. Eval's own switch is done by 10.
Done when: `terraform validate` and `terraform test` pass; `actionlint` clean; `git grep -nE "FIRESTORE_DATABASE|firestore_database|database_id"` outside `docs/` is 0; the real plan expectations (DB replace, env removal, TTL destroy) are logged for Task 10.

## Task 4 — Address table and env-difference inventory
What it is / what it means: Before merging, every address that changes and every env difference must be written down so moved blocks and flags are not guessed (R2 Task-1 table, R3).
What changes at a high level: Compare the prod root and `isolated-environment` and produce one working table: resource, unified address, gate (tfvars value or flag), moved block. Cover module `prod`→`environment`, `hosting_site.app`→`.this`, newly counted `x`→`x[0]`, `api[0]`→`api`, apis list, WIF condition/mapping, deployer principal, registry role, identity provisioner, domain, notification channel, previews, cross-project readers, `google_firebase_project`. Anything not expressible as a value without a live IAM change is marked env-gated file. Table is kept in the task log, not a doc.
Done when: every address difference between the two roots appears in the table; no row implies an IAM convergence; table reviewed against `terraform state list` outputs if available read-only.

## Task 5 — One root, env folders, `tf.sh`
What it is / what it means: The merge itself: one root at `infra/`, two separate states, env data under `infra/<env>/` (R1, R2, D1-D2, D5; `state_identity` dropped).
What changes at a high level: Unify `variables/main/versions/outputs/identity/deployer/domains/previews/monitoring` per the table; `var.environment` in {prod, staging}, partial `backend "gcs" {}`, project validation for both. Add committed `infra/<env>/backend.hcl` and `terraform.tfvars` (`*.tfvars` leaves `.gitignore`; `live.tfvars` stays ignored). Write `infra/tf.sh <env> <cmd>` (per-env `TF_DATA_DIR`, `init -reconfigure`, var-files).  No `terraform_data.state_identity` (dropped, rule 17): `tf.sh` plus `project` validation guard operator mix-up. Delete `infra/isolated-environment/`. Env differences stay as values or few flags, not scattered `environment ==`.
Done when: `infra/tf.sh prod validate` and `infra/tf.sh staging validate` pass offline; `terraform fmt -check -recursive` clean; `tf.sh` pairs each env with its own backend and tfvars (wrong-env project fails `project` validation); no `state_identity` resource exists.

## Task 6 — Moved blocks, identity script, staging provisioner
What it is / what it means: Plan-proven state moves, the deliberate `identity-config.py` cleanup, and staging parity for the identity provisioner (R3, O4).
What changes at a high level: Add `moved` blocks for every row in Task 4's table (one set serves both states). Remove the "PRD R4"/"SP00" comments from `infra/scripts/identity-config.py` (its hash trigger will replace prod `identity_policy`, accepted). Enable the password-policy/email-URL provisioner for staging via tfvars.
Done when: `terraform validate` passes with the blocks; `identity-config.py` test passes; plan expectations are documented in the task log (moves, prod `identity_policy` replace, staging provisioner add, plus Task 13's items; nothing else); real plans run in Task 10.

## Task 7 — `terraform test`
What it is / what it means: Plan assertions test values and survive refactors, unlike `.tf` text greps (R7, D12).
What changes at a high level: Write `infra/tests/environment.tftest.hcl` with mocked providers: merge `isolation.tftest.hcl` (drop eval runs, add prod); port voice SA holds only expected grants, deployer Firebase IAM (the real-403 regression), and prod deployer admitting only the `production` principal. Delete `isolation.tftest.hcl` and the ported `.py` tests.
Done when: `terraform test` passes offline for both envs and contains the three ported assertions.

## Task 8 — Script and test pruning
What it is / what it means: Cut the infra test set 15 → 3 and remove dead scripts (R7, D13).
What changes at a high level: Delete `infra/bootstrap.sh`, `infra/isolated-environment/bootstrap/`, `infra/scripts/install-tools.sh`, the `*.example` files (`infra/terraform.tfvars.example` and `isolated-environment/examples/*`), the eight text-grep tests, `test_eval_backend_service.py`, `test_eval_module.py`. Keep `create-test-user.py`, `identity-config.py`, `seed-secrets.py` and their three tests; drop `seed-secrets.py`'s eval `--allowlist` path. Keep `.terraform-version`. Move `infra/isolated-environment/README.md` to `infra/README.md` and fix only the paths it breaks; no other docs.
Done when: `pytest infra/scripts` runs exactly 3 tests, green; no `.tf` text-grep test remains; `infra/` holds the R1 tree.

## Task 9 — Infra CI job and path filters
What it is / what it means: CI proves the new root without applying anything (R8).
What changes at a high level: `infra` job runs `fmt -check -recursive`, `init -backend=false`, `validate`, `terraform test`, then the 3 Python tests. Path filters per R8: `infra` = `infra/**/*.{tf,tfvars,hcl}` and `infra/{scripts,tests}/**`; `api` also `infra/models.yaml`, `infra/*/*.yaml`; rules job on `firebase/**`. `pr-preview.yml` drops `config/**`.
Done when: `actionlint` clean; filter outputs match expectation on sample diffs (tf-only, yaml-only, firebase-only); no CI step applies Terraform; `infra` job under 5 minutes.

## Task 10 — State checks and plan gate (done)
What it is / what it means: Separate pre-merge read-only checks from the authorized post-merge plans. Read-only prechecks and both post-merge plans were done and recorded (see [evidence.md](../../post-revamp-followups-20261128-2057/00-readiness/evidence.md) Task 3).
Before merge: read prod state to confirm whether `google_secret_manager_secret.provider` and `google_billing_budget.monthly` remain; inspect the retired staging `state_identity` and historical addresses in the appropriate separate states. Run the project-scoped retired-domain `--domains-only --dry-run` check without a PATCH. Record actual observations; any required state removal/domain PATCH stays a separately authorized, plan-gated follow-up. Do not infer absence from source or mocks.
Post-merge: collect live deployed `git_sha`/`llm_*` into ignored per-env `live.tfvars`; use `infra/tf.sh` to plan staging then prod against their separate backends. Expected `google_*` changes must be reviewed explicitly: staging named database and dependent indexes/session-status TTL transition to `(default)`; four existing staging database IAM conditions retarget to `(default)`; Cloud Run database env entries disappear; retired `email_rate_ttl` is destroyed. Production identity provisioner replacement and staging provisioner addition are also expected. Resource-address moves must preserve the corresponding live resources; any other resource change stops execution for review. The named DB uses `ABANDON`, so replacement does not establish deletion.
Done when: read-only prechecks and both actual plans are recorded and accepted, with no unexplained changes. Source-derived fixtures and offline test plans do not satisfy this task.

## Task 11 — Apply and verify (done)
What it is / what it means: Review post-merge plans, then use plain interactive `infra/tf.sh staging apply` and `infra/tf.sh prod apply` in order, reviewing each proposed operation again and proving each resulting state. Saved-plan apply is unsupported by the final wrapper.
Ordered first-deploy gate: **before merge**, establish a hold on the first automatic `deploy-staging` run: successful main push CI triggers that workflow. Keep the hold until the staging `(default)` database and four IAM condition changes have been applied and verified. Then release/run deployment for the exact accepted main candidate, verify its Firestore/default-database and image checks, and only then continue with the accepted production plan/apply sequence. The hold was an operational prerequisite; it was honored (see [evidence.md](../../post-revamp-followups-20261128-2057/00-readiness/evidence.md) Task 4/7).
After staging has safely cut over, explicitly delete the abandoned named `staging` database under the existing approved data-discard decision and verify its absence; Terraform `ABANDON` alone leaves it live. Re-plan both environments after their applies and verify no unexplained differences. Confirm no `FIRESTORE_DATABASE` setting in the deployed candidate and that `check_config.sh --image` passes.
Done when: accepted staging and prod applies and empty follow-up plans are recorded, staging has only `(default)`, and the exact main candidate's staging Firestore/image/deployment checks pass. Staging applied, named database deleted, and the prod plan came back empty; deploy-staging and deploy-prod checks passed (see [evidence.md](../../post-revamp-followups-20261128-2057/00-readiness/evidence.md) Task 4/5/7/8).

## Task 12 — Follow-up cleanup and acceptance (done)
What it is / what it means: Retire temporary handover declarations only after both migrations and live absence checks, then complete acceptance.
What changes at a high level: Delete `moved` blocks only after both states have consumed them. Remove 01's `removed {}` blocks, `retired_authorized_domains` and `app_staging_site_id` only after the state/domain gates prove they are safe and both subsequent plans remain empty; keep `deployer_staging` prod-only. Confirm 03 handover items are gone and check all readers of 07's `web/.firebaserc` `app-staging` value before dropping it. Delete unused `STAGING_VITE_FIREBASE_{API_KEY,APP_ID,AUTH_DOMAIN,MESSAGING_SENDER_ID,STORAGE_BUCKET}` GitHub vars in the authorized follow-up; retain `STAGING_VITE_CONTACT_EMAIL`. Sweep active-code acceptance references with scoped exceptions for legitimate Terraform database resource declarations and historical rollback selection; do not claim an impossible blanket zero for `firestore_database`.
Done when: native Terraform validation/tests and both real plans pass after cleanup, three retained Python test files remain, and AC1–7 are recorded with live/hosted evidence where required. Hosted gates were recorded (main CI green; Nightly Firefox/WebKit DEFERRED; agent visual review done); see [evidence.md](../../post-revamp-followups-20261128-2057/00-readiness/evidence.md) Task 9. `engine-v1` and eval Phase 4 follow after merge under their own authorization.

## Local implementation evidence

Tasks marked done mean source implementation and the local checks in their task artifacts, not live migration completion. Task 4 is a source-address inventory, not a state read. Tasks 3/5/6/13 have only offline/mocked configuration and move evidence; their real plan/apply effects remain Tasks 10–11. Task 8 retains **3 Python test files / 57 tests**, not three test cases. Task 9's exact cached-provider local infra run passed **13 native runs (11 assertion plans, 2 mocked child fixture setup applies without provisioners)** plus those 57 Python tests in **17.41 s**; hosted five-minute budgets remain unobserved. See [final checkpoint](code-2026-11-29-final-checkpoint.md), the individual task artifacts, [application receipt](code-2026-11-29-0348-final-app.md), and [rollback proof](code-2026-11-29-production-rollback.md).

`GCP_PROJECT`, `GCP_REGION` and `PROD_LLM_*` GitHub vars are optional by design; no variable is set here. Frozen docs remain out of scope. No PR or owner-only approval has been completed by this local checkpoint.
