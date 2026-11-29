# 00 Readiness evidence

## Task 1

00 Task 1 evidence: rerun of main CI (code identical to ab7ef40f; bb052d99 is docs-only merge #91).

- Run: https://github.com/Onolys/onolys/actions/runs/46311752252 (commit bb052d99)
- Conclusion: success. All jobs success, including `web-e2e` and `required`
  (guards, changes, api-image, engine, api-emulator, api-rules, infra, api-unit, web-e2e, web, api-coverage, required).
- Earlier failure: run 46294275465 on ab7ef40f, `web/tests/e2e/mobile.spec.cjs:33` (stuck on /sessions/new, helpers.cjs:145, 8 s timeout).
- Classification: flake (same code passed on rerun). Task 2 hardens the helper.

## Task 2

- `uploadSession` (web/tests/e2e/helpers.cjs) registers waits for POST /sessions and POST /sessions/{id}/audio before clicking Start (not /audio/complete, which fires after navigation), then asserts both ok, then the URL.
- 30 s URL timeout, retries 0.
- No issue opened: cause unattributable; helper now fails at the waitForResponse step naming the request if Start is swallowed.

## Task 3 — Infra prechecks and plans (read-only)

Date 2026-11-29. No writes to GCP. Plans run with `-lock=false -input=false -no-color`.

### Commands run
- `infra/tf.sh staging init`, `infra/tf.sh prod init`: OK (backends reachable, providers google/google-beta 6.50.0). No permission-denied.
- `infra/tf.sh <env> state list` (staging 127 addrs, prod 116) and `state show` for selected addresses.
- `python3 infra/scripts/identity-config.py --project <p> --domains-only --dry-run` for `onolys` and `onolys-staging`.
- Python urllib + ADC: Firestore Admin `GET /v1/projects/<p>/databases` (+ `databases/staging`), Cloud Run Admin v2 `services` list per project.
- `infra/tf.sh staging plan`, then `infra/tf.sh prod plan` (full text kept in git-ignored `infra/<env>/.terraform/plan.txt`; staging pre-resend variant in `plan-pre-resend.txt`; not committed).

### State reads
- Prod `google_secret_manager_secret.provider`: PRESENT, 3 instances (`module.environment...provider["ANTHROPIC_API_KEY"|"GEMINI_API_KEY"|"OPENAI_API_KEY"]`; staging has same 3).
- Prod `google_billing_budget.monthly`: ABSENT from prod state (no `billing_budget` address; also no resource in `infra/*.tf`). Only APIs `billingbudgets`/`cloudbilling` enabled.
- Staging `terraform_data.state_identity`: ABSENT from staging state (and prod).
- State is already in the unified layout: all resources are `module.environment.*` (moves consumed by #88; no `moved`/`removed` blocks remain). `email_rate_ttl` absent from both states.
- Staging state DB `module.environment.google_firestore_database.db` id `projects/onolys-staging/databases/(default)`, `deletion_policy=ABANDON`, delete protection ENABLED. Staging field `session_status_ttl`, `deployer_indexes`, `voice_datastore_user`, `datastore_user[api|worker]` IAM conditions already reference `(default)`.

### identity-config dry-run
Both projects: exit 0, no PATCH printed (no domain changes pending).

### Firestore databases (Admin API)
- Staging `(default)` EXISTS (FIRESTORE_NATIVE, delete protection enabled). Named DB `staging`: 404 NOT_FOUND (does not exist; list returns only `(default)`).
- Prod: only `(default)` (delete protection enabled).

### Live values (Cloud Run v2) written to ignored live.tfvars
- Staging: git_sha `6d81bbb1d698c1005d553b3aa778cc7efba0ddae`, llm anthropic / claude-sonnet-5-5 / high; api service still carries env `FIRESTORE_DATABASE=staging`; RESEND_API_KEY secret ref present on api+worker, so `resend_secret_wired = true` added to staging live.tfvars (without it plan shows 5 spurious destroys: worker_auth_email role+members, api_firebaseauth_admin, resend_worker IAM, plus resend env removal).
- Prod: git_sha `d93f7b481b66fd5fd413e0fdb6e34177bf41e219`, llm_* empty strings; resend wired false (matches).
- `infra/{staging,prod}/live.tfvars` confirmed git-ignored (`infra/.gitignore`). `.plan-out/` is NOT ignored, so plans were kept under ignored `infra/<env>/.terraform/`.

### Plan summaries
| Env | Result |
|---|---|
| staging (final, resend wired) | Plan: 1 to add, 1 to change, 1 to destroy |
| staging (no resend override) | Plan: 1 to add, 2 to change, 5 to destroy (superseded; artifact of missing live override) |
| prod | No changes |

### Classification vs 09 Task 10 expected set
Staging final:
- `terraform_data.identity_policy` replace (trigger list drops an empty element): EXPECTED (staging provisioner/identity change).
- `module.environment.google_cloud_run_v2_service.api` in-place, removes env `FIRESTORE_DATABASE=staging` (also drops computed revision/name attrs): EXPECTED (Cloud Run DB env removed).
Not in plan, because already applied/absent: staging named DB -> (default), indexes/TTL, four IAM condition retargets, `email_rate_ttl` destroy, address moves. State already shows (default); these are already complete, not deviations.
Prod: no changes. The expected "prod identity provisioner replace" did NOT appear (prod `identity_policy` hash already current). Not a defect; record as difference from expected.

Deviations: none unexplained, provided `resend_secret_wired = true` is kept in staging live.tfvars. Note for apply: the old staging api revision env `FIRESTORE_DATABASE=staging` would only be removed by the apply; the named `staging` DB is already gone, so the live api currently points at a nonexistent DB until applied/redeployed (verify before relying on staging api).


## Task 4 — Staging apply, delete named DB, verify

Date 2026-11-29.

### Commands
- `gh run watch 46312137997`: deploy-staging concluded `success`. New api revision live, git_sha `bb052d9929767bd70f2d15e1616f4ceaac2f647f` (llm anthropic / claude-sonnet-5-5 / high unchanged). Ignored `infra/staging/live.tfvars` git_sha refreshed from Cloud Run v2 API (ADC); `resend_secret_wired = true` kept.
- `infra/tf.sh staging plan` then `infra/tf.sh staging apply -auto-approve` (wrapper passes env vars, no saved plan, locking on), then `infra/tf.sh staging plan`.
- Python urllib + ADC: Cloud Run v2 services, Firestore Admin databases / indexes / fields; `curl /v1/healthz`.

### Plan before apply: 1 to add, 1 to change, 1 to destroy (exactly the accepted set)
- `terraform_data.identity_policy` replace (triggers_replace drops empty element).
- `module.environment.google_cloud_run_v2_service.api` in-place: removes env `FIRESTORE_DATABASE=staging` (plus computed template revision/container name).
- Nothing else.

### Apply
Succeeded (1 added, 1 changed, 1 destroyed); outputs printed.

### Verification
- Post-apply `infra/tf.sh staging plan`: No changes.
- Firestore databases in onolys-staging: only `projects/onolys-staging/databases/(default)`; `databases/staging` returns 404 (named DB already deleted before this task; deletion was not part of this apply since ABANDON policy).
- `(default)`: 2 composite indexes (managed via firebase/ rules, not Terraform state); TTL field `expire_at` state ACTIVE (state has `google_firestore_field.session_status_ttl`, db `(default)`).
- Live api service env no longer contains `FIRESTORE_DATABASE`.
- Staging api `GET /v1/healthz` -> 200 `{"status":"ok","service_mode":"api","code_version":"bb052d9..."}` (path is `/v1/healthz`; `/healthz` is 404).

### Notes
- Plain `-auto-approve` was accepted by tf.sh.
- Apply output echoed public Firebase web config values; none recorded here.


## Task 7 — Deploy main to staging, smoke

Date 2026-11-29. Deploy already done (run auto-triggered on main HEAD); verified only, no redeploy.

### Checks
- `gh run view 46312137997`: conclusion `success`, headSha `bb052d9929767bd70f2d15e1616f4ceaac2f647f`. All jobs success: build, rules, deploy-api, deploy-worker, deploy-voice, web, sweep-previews, smoke (smoke step "GET /v1/healthz through the Hosting rewrite" success).
- Cloud Run v2 API (ADC): api, worker, voice staging all run image `us-central1-docker.pkg.dev/onolys-staging/onolys/api@sha256:01efeac7b0b6060cfb85b89074abddfd1b4690ae61178d8798646b863bbc546f`.
- `scripts/ci/check_config.sh --image <that digest>` (docker login via ADC token, isolated DOCKER_CONFIG): `config guard: ok`, rc=0.
- healthz code_version (expected bb052d9929767bd70f2d15e1616f4ceaac2f647f):
  - api `/v1/healthz` 200 `{"status":"ok","service_mode":"api","code_version":"bb052d9929767bd70f2d15e1616f4ceaac2f647f"}`
  - voice `/v1/healthz` 200 service_mode voice, code_version bb052d9929767bd70f2d15e1616f4ceaac2f647f
  - worker: unauthenticated 403 (private service; expected). Same image digest as api, so same code_version.
- Firestore `(default)` on onolys-staging via REST + ADC, throwaway doc `_smoke/task7-<ts>`: write 200, read 200 (value matched), delete 200, re-read 404. Doc removed.
- Live api path: smoke job (healthz through Hosting rewrite) green; api serves 200 after FIRESTORE_DATABASE removal (Task 4).

### Result
Pass. No failures.


## Task 5 — Prod apply, re-plan both envs empty

Date 2026-11-29.

- Cloud Run v2 API (ADC), project `onolys`: api/worker/voice services all `GIT_SHA=d93f7b481b66fd5fd413e0fdb6e34177bf41e219`, `LLM_PROVIDER`/`LLM_MODEL` empty. Matches ignored `infra/prod/live.tfvars` (git_sha d93f7b48, llm_* empty); no refresh needed.
- `infra/tf.sh prod plan`: No changes. No apply needed (prod already converged; Task 3 same result).
- `infra/tf.sh staging plan`: No changes.
- `infra/tf.sh prod validate`: Success. `infra/tf.sh prod fmt -check -recursive`: only flags the git-ignored `prod/live.tfvars` and `staging/live.tfvars` (local override files, not committed config); all tracked files clean.


## Task 6 — Post-apply cleanup sweep

Date 2026-11-29. Scoped AC1-7 acceptance sweep by grep; no leftovers, no cleanup edits. `terraform test` not run locally (runs in CI `infra` job).

- AC1 paths absent: `config/`, `infra/isolated-environment/`, root `firebase.json`/`.firebaserc`, `api/firebase.json`, `firestore-rules-test/` all `[ -e ]` false.
- AC1 grep `git grep -nE "config/(prod|staging|models)|isolated-environment|firestore-rules-test|api/firebase\.json" -- . ':!docs'`: only image-path hits (excepted): `.github/workflows/ci.yml:261`, `api/Dockerfile:5,29-31`, `infra/README.md:72`, `scripts/ci/check_config.sh:14` (all `/app/config/...` or in-image `config/models.yaml`).
- AC4 grep `git grep -nE "FIRESTORE_DATABASE|firestore_database|database_id" -- . ':!docs'`: only `google_firestore_database` declaration/refs (excepted): `infra/modules/environment/main.tf:10,143,207`, `voice.tf:43`, `infra/tests/environment.tftest.hcl:428,529`. No `FIRESTORE_DATABASE`, no `database_id`. No rollback-selection hits.
- AC4 `firebase/firebase.json`: single `firestore` config block (rules + indexes); second `firestore` match is the emulator port. Staging has only `(default)` DB (Task 4).
- AC2: validate success; fmt clean for tracked files (Task 5).
- AC3: Task 4/5 plans: api env diff only `FIRESTORE_DATABASE` removal (applied).
- AC5: both plans re-run "No changes" (Task 5).
- AC6: `infra/scripts` tests: `test_create_test_user.py`, `test_identity_config.py`, `test_seed_secrets.py` (3); `infra/tests/` holds only `environment.tftest.hcl` (no `.tf` text-grep tests).
- AC7 `git ls-files | grep -i moved` empty; `git grep -nE '^\s*(moved|removed) \{' -- infra` empty.
- `git grep -nE 'retired_authorized_domains|app_staging_site_id' -- . ':!docs'`: empty.
- `gh variable list -R Onolys/onolys | grep STAGING_VITE`: only `STAGING_VITE_CONTACT_EMAIL` (no `STAGING_VITE_FIREBASE_*`).
- `web/.firebaserc` keeps `app-staging` -> `onolys-app-staging` (live deploy target).

## Task 9 — Record hosted gates (06/08) and Nightly cause

- Green main run https://github.com/Onolys/onolys/actions/runs/46311752252 (bb052d99). Durations: api-unit 30 s, api-emulator 2m01, api-rules 25 s, api-coverage 9 s, api-image 1m14, required 5 s, web 1m32, web-e2e 3m47; all under 5 min. Critical path about 4m03.
- Budget check prints only on pull_request events; push run has no line. Latest PR run with real jobs (46275178803): "PR required path so far: 147.4s + 10s completion reserve (target 270s, limit 300s)".
- 06 T9/T10 and 08 T7/T11 rows set done with links; 06 `engine-v1` tag and uv-subdir spike stay deferred.
- Screenshots (artifact web-e2e-results, 56 shots) reviewed; findings in 08 TASKS: dark account menu captured mid-fade; mobile sample report summary table STATUS column tight/clipped at 390px (possible rule 1 follow-up).
- Nightly: 2026-11-29 run 46279696217 browser-matrix firefox (5 failed: interview mic status, axe "Page crashed" x4) and webkit (11 failed: signup verify redirect stays on /verify-email, sessions-list link missing, /v1/usage wait timeout). None go through uploadSession. DEFERRED, cause: Firefox/WebKit browser-specific e2e failures (page crash under axe, verify-email next-redirect, mic test), not the hardened helper. 2026-11-27 run 46036485298: browser-matrix firefox/webkit both success (only api-flaky/required failed, a pre-revamp lane), so no browser failure that day. 2026-11-28 passed.

## Task 8 — Deploy main to prod

Date 2026-11-29. Owner-approved deploy-prod run https://github.com/Onolys/onolys/actions/runs/46312850078 on main `bb052d9929767bd70f2d15e1616f4ceaac2f647f`.

- Jobs: resolve, rules, web, deploy-api, deploy-worker, deploy-voice, smoke, tag all `success`.
- Tag `prod-2026-11-29.2` -> `bb052d99`.
- Cloud Run v2 API (ADC, project `onolys`): api, worker, voice prod all `GIT_SHA=bb052d9929767bd70f2d15e1616f4ceaac2f647f`, same image digest.
- healthz (expected bb052d9929767bd70f2d15e1616f4ceaac2f647f):
  - api `https://onolys-api-prod-abqdbolrda-uc.a.run.app/v1/healthz` 200 `{"status":"ok","service_mode":"api","code_version":"bb052d9929767bd70f2d15e1616f4ceaac2f647f"}`
  - voice `https://onolys-voice-prod-abqdbolrda-uc.a.run.app/v1/healthz` 200 `{"status":"ok","service_mode":"voice","code_version":"bb052d9929767bd70f2d15e1616f4ceaac2f647f"}`
  - worker: unauthenticated 403 (private; expected). Same image as api.

Result: pass.
- AC4: prod runs bb052d99 (pre-merge main). After this PR merges, main differs only by web/tests/e2e/helpers.cjs and docs — code-equivalent; no redeploy (accepted deviation).
