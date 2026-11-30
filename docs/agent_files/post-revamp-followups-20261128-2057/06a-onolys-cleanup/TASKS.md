---
status: draft
summary: 16 tasks - docs (architecture fold, eval docs/stale paths), voice 7 -> 3 modules, SESSION_CAP_DAY, read_range, engine constant, live-tfvars, WIF var names, resolver SA, Resend SMTP, admin retirement, Claude docs.
date: 2026-11-29
---
# Tasks: 06a Onolys cleanup + Resend SMTP + shared range read + engine constant
Source of truth: [PRD.md](PRD.md). Branch off onolys main after 01 and 00 land. Code, doc and script work needs no live state and goes first; every Terraform apply, `gh` variable move and deploy comes after, run one apply at a time (staging then prod). CI already runs tests on push and PR (`.github/workflows/ci.yml`), so no CI task. Builder rules: no legacy/backcompat (rule 16); agents do every step except the owner rows listed at the end. Per-task tests are the ones created or impacted; the full suite runs only at ship.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Rewrite `architecture.md`, fold ADRs, delete `docs/decisions/` | none | done |
| 2 | Drop eval docs, fix stale `engines/` paths, retire admin section in `local-setup.md` | 1 | done |
| 3 | Voice: merge adapter modules into `provider.py` | none | done |
| 4 | Voice: merge `interviews` + `routes` into `service.py` | 3 | done |
| 5 | Voice: `relay.py` imports, `__init__` docstring, test_relay, line-count check | 4 | done |
| 6 | `BlobStore.read_range` | none | done |
| 7 | Export `MAX_CHANGE_GOAL_CHARS` (next engine version) | 01 merged | done |
| 8 | Rename `EVAL_CAP_DAY` to `SESSION_CAP_DAY` (code, Terraform, docs) | none | done |
| 9 | `live-tfvars.py` and `tf.sh` auto-fill | none | done |
| 10 | WIF/SA var rename in workflows and docs; single-cut var move | none | done |
| 11 | Release-resolver identity, cutover, remove `deployer_staging` | 9, 10 | done |
| 12 | Apply `SESSION_CAP_DAY` and `resend_secret_wired` tfvars; plans empty | 8, 9, 11 | done |
| 13 | Identity config: `CUSTOM_SMTP` sender, staging first | none | done |
| 14 | Prod Resend activation: apply, sender, `callbackUri`, inbox smoke | 12, 13 | done |
| 15 | Admin site retirement | 12 | done |
| 16 | Claude docs rename/delete | none | skipped (owner decision) |

## Task 1 — Rewrite `architecture.md`, fold ADRs, delete `docs/decisions/`
What it is / what it means: R1. Architecture doc must match the real layout so coding rule 13 (one architecture doc instead of ADRs) is true.
What changes at a high level: Rewrite to `web/`, `api/` (worker and voice modes), `engine/` (`onolys_engine`), `infra/`, and eval as a separate repo (one paragraph with link). Add a short "Decisions" section per surviving ADR (0020, 0021, 0022, 0024, 0025) and one line each for the superseded 0017-0019, 0023. Delete all of `docs/decisions/`; repoint links in `docs/README.md`, `AGENTS.md`, `coding-rules.md` rule 13 (text kept), `docs/reference/README.md` and any other `decisions/00xx` hit.
Done when: every path named in `architecture.md` exists (checked by `ls`); `grep -rn "engines/\|onolys_engine_core\|MitiEngine\|decisions/00"` on architecture and the touched links is empty; a relative-link check over `docs/` shows no dead links (AC1, AC2). Docs only, verified by those greps.

## Task 2 — Drop eval docs, fix stale `engines/` paths, retire admin section in `local-setup.md`
What it is / what it means: R2, Decision 8. Eval owns its docs now; onolys copies go (history keeps them).
What changes at a high level: Delete `reference/{eval-site,eval-datasets,backend-api}.md` and `implementation/isolated-environments.md`. Strip eval text from `reference/infra.md` (eval activation, eval access, eval rows in var tables, isolated-staging release block). Fix links in `reference/README.md`, `implementation/README.md`, `staging-e2e.md`. Rewrite remaining `engines/` paths (contracts, llm-client, logging-and-phi, configuration, specs, logging, warnings refs) to `engine/src/onolys_engine/...`. Remove `## Retired admin frontend` from `local-setup.md`, keeping the main-app link.
Done when: the four eval docs are gone; the AC1 grep and a dead-link check over `docs/` are clean; no "eval" infra sections remain in `infra.md` (grep).

## Task 3 — Voice: merge adapter modules into `provider.py`
What it is / what it means: R3, Decision 1 (owner-approved: 3 modules, each <= 500 lines). Provider side imports nothing from service or relay.
What changes at a high level: Merge `__init__.py` (adapter Protocol, events), `providers.py`, `gemini_live_vertex.py` and `clock.py` into `voice/provider.py`, trimming only real duplication and dead code (about 50 lines). No re-export shims. Update importers (`factory.py`, `app.py`, `audio/uploads.py`) and any monkeypatch string paths touching these names. Merge the clock, providers and live tests into `api/tests/voice/test_provider.py`, test-first (move tests, watch them fail on import, then merge).
Done when: `pytest api/tests/voice/test_provider.py` passes; `wc -l voice/provider.py` <= 500 (or the PR states the overage and why); the old files are deleted.

## Task 4 — Voice: merge `interviews` + `routes` into `service.py`
What it is / what it means: R3. Service depends one way on provider.
What changes at a high level: Merge `interviews.py` (lifecycle, scenarios, sweep) and `routes.py` into `voice/service.py`; update `app.py`, `factory.py` imports and monkeypatch paths. Merge the interviews, sweep, lifecycle, end-idempotency, scenarios, loader-error and transaction tests into `test_service.py`.
Done when: `pytest api/tests/voice/test_service.py` passes; `wc -l voice/service.py` <= 500; no import from service back into provider; the old files are deleted.

## Task 5 — Voice: `relay.py` imports, `__init__` docstring, test_relay, line-count check
What it is / what it means: R3 and AC3. Final shape of the voice package.
What changes at a high level: Point `relay.py` at the new provider names without growing past 500 lines; reduce `voice/__init__.py` to a docstring (no re-exports); keep `voice/data/`. Merge relay, relay_gaps and relay_ownership tests into `test_relay.py`.
Done when: `ls api/src/onolys_api/voice/*.py` is exactly `__init__.py provider.py relay.py service.py`; `ls api/tests/voice` is exactly `test_provider.py test_relay.py test_service.py`; `wc -l` of the three modules each <= 500; `pytest api/tests/voice` passes; app import smoke (create app) works (AC3).

## Task 6 — `BlobStore.read_range`
What it is / what it means: R9, Decision 6. A shared byte-range primitive that 06b imports instead of reaching into client internals. This PR adds it only; `audio/validate.py` is unchanged.
What changes at a high level: Add `read_range(key, start, length) -> bytes` to the `BlobStore` Protocol, `GcsBlobStore` (range download, `NotFound` to `BlobNotFoundError`) and `LocalBlobStore` (seek and read), test-first with the local store.
Done when: tests pass for the local store (start/length, past EOF returns fewer bytes, missing key raises `BlobNotFoundError`) and a GCS unit test with a stubbed client covering short-file and not-found cases (AC9).

## Task 7 — Export `MAX_CHANGE_GOAL_CHARS` (next engine version)
What it is / what it means: R10, Decision 7. Constant only, no enforcement, no behaviour change; eval imports it in 06b. Needs 01's changelog format and parser test.
What changes at a high level: Add `MAX_CHANGE_GOAL_CHARS = 4000` to the engine constants, export from `public.py` and `onolys_engine`. Bump to the next engine version at merge time (pyproject `0.(N+1).0`), add `## engine-v(N+1)` with the `[Engine]` line to `CHANGELOG.md`, relock root `uv.lock`; rebase and retake N if another engine PR merges first.
Done when: a test asserts `MAX_CHANGE_GOAL_CHARS == 4000` and `engine_version()` equals N+1; the changelog parser test passes with the new entry; `uv lock --check` clean (AC10).

## Task 8 — Rename `EVAL_CAP_DAY` to `SESSION_CAP_DAY`
What it is / what it means: R7, Decision 5. Hard rename, same value (10), so a deploy before the apply behaves identically.
What changes at a high level: `Settings.eval_cap_day` to `session_cap_day`, `usage/limits.py`, `test_config.py`, `.env.example`; Terraform var `eval_cap_day` to `session_cap_day` (root, module, `services.tf`, tftest); docs (`configuration.md`, `infra.md`). `AI_CAP_DAY` untouched. Code and tf edits only here; apply is Task 12.
Done when: `SESSION_CAP_DAY=many` raises `ConfigError` in `test_config.py`; limits tests pass; infra tftest passes in CI; `grep -rn "EVAL_CAP_DAY\|eval_cap_day" api infra docs` (excluding `agent_files/`) is empty (AC7, code half).

## Task 9 — `live-tfvars.py` and `tf.sh` auto-fill
What it is / what it means: R6, Decision 4. Deploys own `git_sha`/`llm_*`; Terraform keeps the variables and an operator script fills them so plans stop drifting.
What changes at a high level: New `infra/scripts/live-tfvars.py <env>` reads the four live api-service values via the Cloud Run API with ADC (no `gcloud`) and writes the git-ignored `infra/<env>/live.tfvars`; `tf.sh` runs it before `plan|apply|refresh`. `resend_secret_wired` stays committed in `<env>/terraform.tfvars`, not in live.tfvars. Replace the "operator copies values by hand" text in `infra/README.md` and `infra.md`.
Done when: a unit test parses fixture Cloud Run JSON into the expected tfvars; `tf.sh staging plan` after a CI deploy shows no `GIT_SHA`/`LLM_*` diff without manual edits (AC6).

## Task 10 — WIF/SA var rename in workflows and docs; single-cut var move
What it is / what it means: R5, Decision 3. Uniform `<ENV>_WIF_PROVIDER` / `<ENV>_DEPLOYER_SA` names; IAM model unchanged.
What changes at a high level: In `deploy-prod.yml`, `_deploy-cloudrun.yml` header, `infra.md`, `infra/README.md`, `outputs.tf` description: `WIF_PROVIDER` to `PROD_WIF_PROVIDER`, `DEPLOYER_PROD_SA` to `PROD_DEPLOYER_SA`; staging and preview names stay if already conforming. Cut by agent with `gh variable`: set the new vars, merge the workflow change, delete the old vars, with no deploy-prod in flight (checked via `gh run list`).
Done when: `grep -rn "vars.WIF_PROVIDER\|DEPLOYER_PROD_SA" .github docs infra` is empty; renamed vars exist (`gh variable list`); old ones are gone; a workflow lint or dry run shows the workflow parses (AC5).

## Task 11 — Release-resolver identity, cutover, remove `deployer_staging`
What it is / what it means: R4, Decision 2. `resolve` in deploy-prod gets a read-only staging-project identity admitted only for `deploy-prod.yml` via `job_workflow_ref`; the legacy prod-project `deployer_staging` SA goes last. Needs live state from 00 and OA4.
What changes at a high level: Add the `release-resolver` SA (`run.viewer`, Artifact Registry reader, `serviceusage.serviceUsageConsumer` only) and its own WIF provider in the staging Terraform. Ordered, each step checked: plan gate then apply staging; set `STAGING_RESOLVER_WIF_PROVIDER` / `STAGING_RESOLVER_SA`; point `resolve` at them with staging `PROJECT`/`REGION`; dispatch deploy-prod (or a dry resolve) until `resolve` is green; then a separate prod apply removing `deployer_staging`, its WIF/usage resources, the output, and AR/run reader entries naming it; drop the doc rows.
Done when: a tftest plan assertion shows the resolver holds exactly the three roles; a deploy-prod run's `resolve` job passes via the resolver; `grep -rn "DEPLOYER_STAGING_SA\|deployer_staging" .github infra docs` (excluding `agent_files/`) is empty; both plans empty after apply (AC4).

On 2026-11-30, the owner-approved production release passed all eight jobs, including `resolve` via the staging release resolver. PR #100 merged at `d5405ee08d359816fb5a3abaaf1a036d7e3198fa`, and that exact commit passed main CI and staging deployment. [Production release](https://github.com/Onolys/onolys/actions/runs/46359226290) · [PR #100](https://github.com/Onolys/onolys/pull/100) · [Main CI](https://github.com/Onolys/onolys/actions/runs/46364328277) · [Staging deployment](https://github.com/Onolys/onolys/actions/runs/46364848656)

Staging Terraform removed the legacy account's three Cloud Run viewer grants and Artifact Registry reader grant. The staging API revision `onolys-api-staging-00103-xv8` kept the deployed image and code SHA, set `SESSION_CAP_DAY=10`, and dropped `EVAL_CAP_DAY` and `FIRESTORE_DATABASE`. The revision received 100% of the primary staging API traffic, with tagged preview routing preserved. Hosting's health check returned the merge SHA.

Production Terraform removed the legacy service account, its WIF and service usage grants, and the obsolete output. Both Terraform plans reported no changes after apply. Live IAM confirmed the old account was absent. The resolver retained its workflow-restricted WIF binding and its `roles/run.viewer`, `roles/artifactregistry.reader`, and `roles/serviceusage.serviceUsageConsumer` grants. The obsolete repository variable `DEPLOYER_STAGING_SA` was deleted and its absence verified.

## Task 12 — Apply `SESSION_CAP_DAY` and `resend_secret_wired` tfvars; plans empty
What it is / what it means: Applies the already-merged R7 Terraform rename (stale `EVAL_CAP_DAY` env dropped by the apply) and keeps one clean apply sequence after Task 11.
What changes at a high level: With live-tfvars filled by Task 9, run plan then apply for staging, then prod, one at a time; review that diffs are only the cap env rename. Prod `resend_secret_wired` stays false until Task 14.
Done when: `tf.sh staging plan` and `tf.sh prod plan` both report no changes; deployed api shows `SESSION_CAP_DAY` and no `EVAL_CAP_DAY` in its env (AC7, live half).

## Task 13 — Identity config: `CUSTOM_SMTP` sender, staging first
What it is / what it means: R8(c), staging mirror. Firebase-sent mails (recover/change email) need a custom sender before `callbackUri` can be patched.
What changes at a high level: Extend `identity-config.py` to PATCH `notification.sendEmail` to `CUSTOM_SMTP` (`smtp.resend.com`, 465, user `resend`, sender `no-reply@<verified domain>`), reading the password from Secret Manager at run time and never printing or storing it; add a read-only state check first. Unit tests on the request body with a stubbed client, including that the secret never appears in output. Apply to staging for parity if the owner reuses the key; if the PATCH is rejected, record and fall back to OA7 with `check()` as guard.
Done when: unit tests pass; `--check` on staging reports the sender state (CUSTOM_SMTP, or recorded fallback).

## Task 14 — Prod Resend activation: apply, sender, `callbackUri`, inbox smoke
What it is / what it means: R8(b)-(d). Needs OA1 and OA2 done and OA4 for any deploy.
What changes at a high level: Set `resend_secret_wired = { prod = true }` in `infra/prod/terraform.tfvars`, plan gate, apply (worker env, accessor, `workerAuthEmail_prod` role). Run Task 13's sender setup on prod, then patch `callbackUri` to `https://app.onolys.com/auth/action`. Agent triggers reset, verification and change-email for a test user and reads the test mailbox through the Gmail connector.
Done when: `identity-config.py --check` is ok, sender method is CUSTOM_SMTP, worker revision healthy, prod plan empty; the three mails arrive from the custom sender with links at `app.onolys.com/auth/action` (AC8).

Closure (2026-11-30): The owner closed Task 14 and will verify later. Firebase Auth retains its hosted callback. Verification of the change-email and recover-email links and the three inbox deliveries is deferred. See [OA7 and OA9](../owner-actions.md).

## Task 15 — Admin site retirement
What it is / what it means: R11. Close the retired admin frontend's leftovers; order matters so nothing dangles.
What changes at a high level: In `infra/identity.tf` remove `admin.onolys.com`, `onolys-admin.web.app`, `onolys-admin-staging.web.app` from authorized domains; plan gate; apply staging then prod. Only after that: delete Firebase Hosting sites `onolys-admin` and `onolys-admin-staging` via the Hosting API (ADC) and the `admin.onolys.com` DNS record (OA6 if unreachable). Delete finished items from `docs/agent_files/owner-follow-ups.md` in the main checkout, and the file if empty.
Done when: `infra/identity.tf` has none of the three hosts; both Hosting sites are gone (API list); both plans empty; follow-ups file updated (AC11).

## Task 16 — Claude docs rename/delete
What it is / what it means: R12. Housekeeping the agent tries itself.
What changes at a high level: With the Claude Docs tools rename "Onolys code structure: rules draft" to "Onolys revamp: rules and changes" and delete "Onolys MITI engine: redesign notes". If refused, record OA8.
Done when: both docs verified by a read or search (renamed, deleted), or the refusal is recorded against OA8 (AC12).

Closure (2026-11-30): The owner skipped this task. See [OA8](../owner-actions.md).

## Owner-only steps (not tasks)
- OA1: Resend account and `onolys.com` domain verification (DNS records only if the agent cannot edit DNS); needed by Task 14.
- OA2: paste the sending-only Resend key into `resend-api-key-prod`; needed by Tasks 13-14 (staging key reuse only if the owner says so).
- OA4: Owner approval for the SP06a production run used in Task 11 verification is complete.
- OA7 and OA9: Firebase callback and inbox verification are deferred.
- OA6 is the DNS fallback for Task 15.
