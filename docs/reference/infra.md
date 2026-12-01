# Infrastructure runbook

**Audience:** the owner and agents who operate, deploy and debug Onolys on GCP.

Everything here was checked on 2026-11-20 against `terraform output`, `terraform show` (state), the Cloud Run API and Cloud Logging (`entries:list`). Terraform is the source of truth: if this page and `onolys/infra/` disagree, `onolys/infra/` wins, then fix this page. Why the choices were made: [architecture, Decisions](../architecture.md#decisions).

## Overview

Two GCP projects, one per environment: prod in `onolys` (number `1054076260967`), staging in `onolys-staging`. Region `us-central1`. Each project uses its `(default)` Firestore database and its own bucket, queue, service accounts, secrets and Identity Platform pool. One Terraform root (`onolys/infra/`) with environment directories `onolys/infra/prod/` and `onolys/infra/staging/`, run through `onolys/infra/tf.sh <env>` (state in `gs://onolys-tfstate` prefix `infra` for prod and `gs://onolys-staging-tfstate` prefix `environment` for staging; Terraform version in `onolys/infra/.terraform-version`).

> Evaluation infrastructure lives in `eval/infra/` of this repo.

```
Browser -> Hosting site (onolys-app) -> /v1/** rewrite -> Cloud Run onolys-api-prod -> Firestore (default), GCS, Cloud Tasks
Cloud Tasks steps-prod -(OIDC)-> onolys-worker-prod -> STT (location us) + Gemini API (Anthropic API for the `claude` preset)
staging: same shape, project `onolys-staging`, site `onolys-staging-app`, Firestore `(default)`, *-staging services
```

## Resource names

| Resource | staging | prod |
|---|---|---|
| Cloud Run api | `onolys-api-staging` | `onolys-api-prod` |
| Cloud Run worker | `onolys-worker-staging` | `onolys-worker-prod` |
| Firestore database (Native, `us-central1`) | `(default)` | `(default)` (delete-protection on) |
| GCS bucket (private) | `onolys-audio-staging` | `onolys-audio-prod` |
| Cloud Tasks queue | `steps-staging` | `steps-prod` |
| Service accounts (`@<project>.iam.gserviceaccount.com`) | `api-staging`, `worker-staging`, `tasks-invoker-staging`, `deployer-staging` | `api-prod`, `worker-prod`, `tasks-invoker-prod`, `deployer-prod` |
| Secret `uid-hmac-key-{env}` | `uid-hmac-key-staging` | `uid-hmac-key-prod` |
| Secret `resend-api-key-{env}` (shell; owner seeds the value) | `resend-api-key-staging` | `resend-api-key-prod` (shell only; not wired) |
| Secret `<base>-{env}` per `llm_secrets` / `stt_secrets` entry (default bases `gemini-api-key`, `anthropic-api-key`) | `gemini-api-key-staging`, `anthropic-api-key-staging` | `gemini-api-key-prod`, `anthropic-api-key-prod` |
| Log-based metric (5xx) | `onolys-api-5xx-staging` | `onolys-api-5xx-prod` |
| Alert policies | none while `staging_alerts=false` | `Onolys failed step/run (prod)`, `Onolys api 5xx rate (prod)` |
| Hosting site | `onolys-staging-app` in project `onolys-staging` (`https://onolys-staging-app.web.app`) | `onolys-app` (`https://onolys-app.web.app`, custom domain `app.onolys.com`) |

Shared (project level): Artifact Registry repo `onolys` (`us-central1-docker.pkg.dev/onolys/onolys`, no cleanup policy, so any earlier sha stays deployable), spend limits are not in Terraform (owner sets the Anthropic Console limit and a Google Cloud billing budget in the consoles; the former `google_billing_budget.monthly` was dropped from state with a `removed` block, `destroy = false`, so the existing budget is untouched), Monitoring channel `Onolys owner email`, Speech-to-Text service agent `service-1054076260967@gcp-sa-speech.iam.gserviceaccount.com` (`objectViewer` on both buckets), Identity Platform config (email+password, min length 8, open sign-up, no MFA). Email verify/reset links need `notification.sendEmail.callbackUri` = `https://app.onolys.com/auth/action` (set only by `python3 onolys/infra/scripts/identity-config.py`, a manual Terraform apply); `python3 onolys/infra/scripts/identity-config.py --check` is a read-only drift check (exit 1 and the remedy if it differs). Not in CI: the deployer SAs hold no Identity Platform read role (would need e.g. `roles/firebaseauth.viewer`).

Sizing (checked on the live services):

| Service | CPU / mem | Timeout | Concurrency | Max instances (staging / prod) |
|---|---|---|---|---|
| api | 1 / 1 GiB | 60 s | 80 | 3 / 10 |
| worker | 2 / 2 GiB | 900 s | 2 | 3 / 3 |

Queue `steps-{env}`: `max_attempts=2`, backoff 5 s to 30 s, `max_dispatches_per_second=5`, `max_concurrent_dispatches = worker_concurrency x worker_max_instances` (6 in both envs). Rule: never let dispatches exceed worker capacity, or Cloud Run answers 429 and burns a task's two attempts. To raise capacity, raise `worker_max_instances` (tfvar); the dispatch cap follows.

Bucket: uniform access, public access prevention enforced, no versioning, soft-delete 0, lifecycle deletes `uploads/` objects older than 1 day, CORS (PUT/HEAD) for the env's app origin (staging also `http://localhost:5173`).

Region note: STT v2 Chirp 3 is not offered in `us-central1`, so STT uses location `us` / endpoint `us-speech.googleapis.com`. That is a provider option in `config/stt_providers.yaml`, not infra.

## Environment variables (Cloud Run)

Set by Terraform (`onolys/infra/modules/environment/services.tf`). Base service values were checked with the Cloud Run API on 2026-11-20; auth-email rows describe the Terraform configuration and its activation gate.

| Var | api | worker | Value |
|---|---|---|---|
| `SERVICE_MODE` | yes | yes | `api` or `worker` |
| `ENV` | yes | yes | `staging` / `prod` |
| `GCP_PROJECT`, `AUTH_PROJECT` | yes | yes | `onolys` |
| `REGION` | yes | yes | `us-central1` |
| `FIRESTORE_DATABASE` | yes | yes | `(default)` |
| `AUDIO_BUCKET` | yes | yes | `onolys-audio-{env}` |
| `TASKS_QUEUE` | yes | yes | `steps-{env}` |
| `TASKS_SA` | yes | yes | `tasks-invoker-{env}@<project>.iam.gserviceaccount.com` |
| `WORKER_URL` | yes | yes | `https://onolys-worker-<env>-<project-number>.us-central1.run.app` (`<project-number>` is that env's own GCP project number; region `us-central1`) (also the OIDC audience) |
| `ADAPTERS` | yes | yes | `real` |
| `BLOB_SIGNER_EMAIL` | yes | no | `api-{env}@<project>.iam.gserviceaccount.com` (signs V4 upload/read URLs through IAM `signBlob`) |
| `SESSION_CAP_DAY` | yes | yes | `10` (per user session runs per UTC day, app-side) |
| `AI_CAP_DAY` | yes | yes | `5` (per user AI interviews per UTC day, app-side) |
| `ROUTES_FILE` | yes | yes | `config/{env}/routes.yaml` (baked into the image; it `extends` `config/routes-base.yaml`; `stt_providers.yaml` and `voice_providers.yaml` sit in `config/`, shared by every environment) |
| `DEFAULT_PRESET` | yes | yes | `default` |
| `CORS_ORIGINS` | yes | no | staging `https://onolys-staging-app.web.app,http://localhost:5173`; prod `https://app.onolys.com` |
| `UID_HMAC_KEY` | yes | yes | secret ref `uid-hmac-key-{env}` (keys the `uid_hash` log field) |
| `APP_BASE_URL` | yes | when activated | staging `https://onolys-staging-app.web.app`, prod `https://app.onolys.com` (module var `app_base_url`; `deploy-staging.yml` re-sets it on the api). The worker receives it only when `resend_secret_wired[env]` is true. Optional for `Settings`: when unset the service starts and `POST /v1/auth/email/verification` answers 503 `email_unavailable` (password reset stays 202 and logs `outcome=unconfigured`). When set it must be an HTTPS origin on a known app host or startup fails. |
| `EMAIL_FROM` | yes | when activated | `Onolys <no-reply@onolys.com>` (module var `email_from`; also in `deploy-staging.yml`) |
| `RESEND_API_KEY` | when activated | when activated | secret ref `resend-api-key-{env}`, only when root map var `resend_secret_wired[env]` is true (default false for both; a revision fails if the secret has no version). Without it verification answers 503 `email_unavailable`; reset still returns generic 202 and its delivery logs `outcome=unconfigured` |
| `GEMINI_API_KEY` (evaluation LLM) and `ANTHROPIC_API_KEY` (only for the `claude` preset) | no | yes | secret refs `gemini-api-key-{env}` and `anthropic-api-key-{env}` (one ref per `llm_secrets` / `stt_secrets` entry, always the env's own secret; staging and prod use separate provider keys) |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_EFFORT` | yes | yes | runtime names shared by staging/prod; sourced independently from `LLM_*` / `PROD_LLM_*` repository variables and validated by each deploy workflow; not set by Terraform. Provider/model must be paired; effort is independent. Empty = preserve route defaults. See "LLM provider and model" |
| `GIT_SHA` | yes | yes | set by CI at deploy. `unset` until the first CI deploy (the services still run the placeholder image `us-docker.pkg.dev/cloudrun/container/hello`) |

There are no STT env vars. No model id appears in infra.

The app owns the defaults (`Settings` in `config.py`). The module variables for `SESSION_CAP_DAY`, `AI_*` default to `null`, which omits the env var; set one in an environment's tfvars only to override it for that environment (prod and staging set none today). STT poll cap settings and `max_audio_s` (`stt_providers.yaml`) are not Terraform inputs.

The two cap vars are integers >= 0 (0 disables that kind). There are no monthly caps: one daily limit per flow (evaluation, AI interview). The old single daily-run-cap var and the `EVAL_CAP_MONTH` / `AI_CAP_MONTH` vars were removed; a leftover value on a service is ignored. `MAX_ACTIVE_RUNS` (concurrent evaluation runs per user) defaults to `1`: one run at a time; `users/{uid}.max_active_runs` overrides per user.

## Per-user limits (Firebase console)

Change one user's limits without a deploy. Defaults come from the env vars above (`SESSION_CAP_*`, `AI_CAP_*`).

1. Firebase console > Firestore. Database `(default)` in the environment's project (`onolys` for prod, `onolys-staging` for staging).
2. Find the uid: Authentication > Users, look up the email, copy User UID.
3. Collection `users`, document `users/{uid}` (the document id is the uid).
4. Add a map field `limits`, e.g. `limits.eval.day = 25`. Shape: `limits = {eval: {day}, interview: {day}}`; every leaf is optional.
5. Integers only. `0` disables that kind for the user. A leaf that is not an integer is ignored (the default applies, a warning is logged).
6. Delete a leaf to return to the default.
7. Takes effect on the next request; no deploy or restart.

The legacy field `daily_cap` is still honoured for the evaluation day cap only (deprecated; use `limits.eval.day`).

Usage counters live in collection `usage`: day doc `{uid}_{YYYY-MM-DD}` with `runs` and `interviews` (old month docs `{uid}_{YYYY-MM}` are no longer read or written). Edit them the same way (lower the number or set 0) to grant a one-off reset. Days are UTC. The first evaluation run of an AI-interview-linked session does not count toward the caps but still takes a concurrent-run slot.

`GET /v1/usage` shows what a user sees: used, effective cap (overrides included) and reset time. `used` can exceed `cap` after a cap is lowered.

## Terraform outputs

Run `onolys/infra/tf.sh <env> output` (needs ADC; see Operating Terraform).

| Output | Use |
|---|---|
| `wif_provider` | GitHub var `PROD_WIF_PROVIDER`. Now: `projects/1054076260967/locations/global/workloadIdentityPools/github/providers/github` |
| `deployer_email` | Deployer service account of the selected environment (`PROD_DEPLOYER_SA` for prod). |
| `hosting_wif_provider`, `hosting_publisher_email` | Production Hosting publisher. Set `PROD_HOSTING_WIF_PROVIDER` and `PROD_HOSTING_SA` respectively. |
| `release_resolver_wif_provider` | GitHub var `STAGING_RESOLVER_WIF_PROVIDER` (staging only). |
| `release_resolver_email` | GitHub var `STAGING_RESOLVER_SA` (staging only): `release-resolver@onolys-staging`, roles `run.viewer` on the 3 services, `artifactregistry.reader`, `serviceusage.serviceUsageConsumer`. |
| `web_env` | `VITE_FIREBASE_*` and `VITE_VOICE_URL` for the selected environment (`PROD_VITE_*` / `STAGING_VITE_*` vars) |
| `required_dns_updates` | DNS records the owner adds (next section) |
| `custom_domain_status` | Hosting verification state per custom domain |

The browser API key is public by design (a Firebase web key); it is not restricted yet (After launch).

## DNS records (owner)

Copied verbatim from `terraform output required_dns_updates` on 2026-11-20 (domain `app.onolys.com`, action `ADD` for both):

| Type | Host | Value |
|---|---|---|
| `CNAME` | `app.onolys.com` | `onolys-app.web.app` |
| `TXT` | `_acme-challenge.app.onolys.com` | `oN6Ib3nIZxSzD2DNyT0R_WP254oUKl4wi-cNxyAVPdg` |

Status then (`terraform output custom_domain_status`): `ownership OWNERSHIP_MISSING`, `host HOST_UNHOSTED`, `cert CERT_VALIDATING`. After the records exist, expect `OWNERSHIP_ACTIVE`, `HOST_ACTIVE`, `CERT_ACTIVE` (minutes to hours).

Re-run the output before adding records: the values change if Hosting changes its desired state, and the TXT value is per-certificate. Remove any conflicting `A`/`AAAA` record on `app.onolys.com` (a `CNAME` cannot coexist with other records on the same host).

No other staging custom domain (`onolys-staging-app.web.app` only).

## GitHub settings the owner must set

Repo `Onolys/onolys` > Settings > Secrets and variables > Actions > Variables (repository level), and Settings > Environments.

Configure `production` for Cloud Run and Rules, and `production-hosting` for Hosting. Each environment requires a reviewer and custom deployment ref policies allowing the `main` branch and `v*` tags. The staging environment is created when `_deploy-cloudrun.yml` first uses it.

The staging and production deployers each use the `github` Workload Identity pool and provider in their own GCP project. The provider checks the `Onolys/onolys` repository and the top-level `workflow_ref`, including when a deployment job calls `_deploy-cloudrun.yml`.

The staging build and production resolver share the [staging registry action](../../.github/actions/auth-staging-registry/action.yml). It validates the staging release target before authenticating as the staging deployer for the build or the read-only staging resolver for production promotion. The production resolver keeps its workflow checkout for the authentication cleanup and reads the resolved commit from a separate worktree.

| Deployer | Top-level workflow | GitHub event and ref |
|---|---|---|
| Staging | `prod-deploy-staging.yml` | `workflow_run` or `workflow_dispatch` on `refs/heads/main` |
| Production | `prod-deploy-prod.yml` | `workflow_dispatch` on `refs/heads/main` or `push` to a `v*` tag. The job must use the `production` environment. |

| Variable | Used by | Value (Terraform output) |
|---|---|---|
| `PROD_WIF_PROVIDER` | deploy-prod, `_deploy-cloudrun` | `wif_provider` |
| `STAGING_WIF_PROVIDER`, `STAGING_DEPLOYER_SA` | deploy-staging, deploy-prod, `_deploy-cloudrun` | staging `wif_provider`, `deployer_email` |
| `STAGING_GCP_PROJECT`, `STAGING_GCP_REGION`, `STAGING_HOSTING_SITE` | deploy-staging, deploy-prod | `onolys-staging`, region (optional, deploy-prod only), `onolys-staging-app` |
| `STAGING_RESOLVER_WIF_PROVIDER`, `STAGING_RESOLVER_SA` | `resolve` step of deploy-prod (read-only) | staging `release_resolver_wif_provider`, `release_resolver_email` |
| `PROD_DEPLOYER_SA` | deploy-prod, `_deploy-cloudrun` | prod `deployer_email` |
| `PROD_HOSTING_WIF_PROVIDER`, `PROD_HOSTING_SA` | prod Hosting release | prod `hosting_wif_provider`, `hosting_publisher_email` |
| `GCP_PROJECT`, `GCP_REGION` | optional; default `onolys`, `us-central1` | leave unset |
| `STAGING_ISOLATED_VITE_FIREBASE_API_KEY`, `_AUTH_DOMAIN`, `_APP_ID` | deploy-staging, deploy-prod (web build) | staging `web_env` keys `VITE_FIREBASE_*` (same names without the `STAGING_ISOLATED_` prefix) |
| `PROD_VITE_FIREBASE_API_KEY`, `_AUTH_DOMAIN`, `_APP_ID` | deploy-prod (web build) | prod `web_env` keys |
| `STAGING_VITE_CONTACT_EMAIL`, `PROD_VITE_CONTACT_EMAIL` | web build | Designated public support email address for each deployment. The build requires a valid `VITE_CONTACT_EMAIL`. |
| `LLM_PROVIDER`, `LLM_MODEL`, `LLM_EFFORT` | deploy-staging, API and worker | optional staging text-route selection; provider/model paired; model is a catalog tier ID |
| `PROD_LLM_PROVIDER`, `PROD_LLM_MODEL`, `PROD_LLM_EFFORT` | deploy-prod, API and worker | optional independent production selection; all blank restores the promoted image's prod route defaults |

`VITE_FIREBASE_PROJECT_ID` is taken from `GCP_PROJECT`/`onolys` in the prod/staging workflows; `VITE_FIRESTORE_DATABASE` is hard-coded per workflow (see Terraform outputs).

### Production Hosting cutover (owner)

Create and protect `production-hosting` before setting its repository variables. Review and apply the production Terraform plan to provision the dedicated `github-hosting` pool and publisher and remove Hosting administration from `deployer-prod`. Set the two Hosting variables from Terraform outputs before dispatching or tagging a release. Release preflight checks that the variables and protected environment are configured before cloud authentication or service changes.

The publisher trusts only the reusable Hosting job in a production release on the supported refs. It has the Firebase Hosting administrator role and the API Keys Viewer and Service Usage Consumer roles used by the CLI. Firebase requires predefined Hosting roles, so the publisher can administer Hosting sites in the production project. The workflow selects only `onolys-app`. Cloud Run and Rules use `deployer-prod`.

The web build checks out the SHA selected by `resolve` and runs without GitHub OIDC or a deployment environment. The protected publish job validates the immutable artifact ID and digest against its producer and the current GitHub run. It extracts static output into a fresh directory and uses the Hosting routing and headers from the reviewed release workflow revision. Use a tag at a reviewed revision containing the split Hosting workflow when triggering a release via a `v*` tag.

In the first authorized release, approve both `production` and `production-hosting`, verify the workflow publishes to `onolys-app` and confirm the same-origin API smoke check returns the selected SHA. A rerun of failed jobs may reuse a successful producer's artifact from an earlier attempt of the same run. An expired artifact requires a new build.
[Firebase Hosting permissions](https://firebase.google.com/docs/projects/iam/permissions/#firebase-hosting-permissions) · [GitHub workflow artifact API](https://docs.github.com/en/rest/actions/artifacts)

### Gemini key: Secret Manager is the source

The live Gemini provider check is not part of Nightly; run it manually with `api/tests/test_live_real_mode.py -m live`. Runtime references stay `gemini-api-key-staging` and `gemini-api-key-prod` for their respective environments; the production key stays only in Secret Manager and is never copied into GitHub. Offline guard: `python3 scripts/ci/check_no_llm_keys_in_pr_workflows.py` and Terraform `fmt -check` / `validate`.

Workflows: `deploy-staging.yml` runs after the `CI` workflow succeeds on `main` (also manual). Before cloud authentication, automatic and manual releases verify that the SHA is still current `main` and has successful push CI in this repository. A stale queued run fails rather than rolling back a newer release. `deploy-prod.yml` is manual (`workflow_dispatch`, input `sha` or `version`) or on a `v*` tag. `nightly.yml` runs 06:17 UTC daily.

`deploy-staging.yml` builds and deploys the staging API, worker, voice service, rules and site. Production promotion remains `deploy-prod.yml`: it requires the app image to have run on staging API, worker and voice services.

## Pull request browser previews

The [Playwright smoke job](testing.md#pull-request-browser-previews) publishes screenshots from synthetic data on an emulator stack. Staging serves the main release independently of pull request tests.

Cloud deprovisioning requires an owner-operated staging Terraform apply. Review the plan for removal of the PR preview federation pool and provider, service account, and IAM grants. Inspect the staging API service template and remove obsolete preview tags and revisions, and check the staging Hosting site and Identity Platform for obsolete channels and authorized domains. Remove the corresponding preview identity variables from GitHub after verifying the retirement.

## Operating Terraform

```bash
bash infra/scripts/install-tools.sh          # pinned terraform to ~/.local/bin
export GOOGLE_APPLICATION_CREDENTIALS=~/.config/gcloud/application_default_credentials.json
onolys/infra/tf.sh staging plan                     # or prod; add -lock=false for a read-only look
onolys/infra/tf.sh staging apply
```

The providers use `user_project_override` with each environment's own project as billing project, so Terraform itself needs no `gcloud`. `terraform plan/apply` is manual (no CI apply). Cloud Run images, env and secret refs belong to the deploy workflows after first create (see "Cloud Run ownership" below). CI-set labels: `commit-sha`, `managed-by` (service + template) and `goog-terraform-provisioned` (template) are ignored via `lifecycle`.

After a CI pinned api deploy (`pin_traffic`, revision named `<service>-<sha7>-<run>-<attempt>`), the next plan shows a harmless `template.revision -> null` on the api (it is deliberately not in `ignore_changes`, otherwise apply fails with 409 "Revision ... with different configuration already exists"); Cloud Run then auto-names the new revision.

Seed secret values outside state (values never printed, never in tfvars):

```bash
set -a; . ~/.config/onolys/keys.env; set +a
uv run onolys/infra/scripts/seed-secrets.py --env staging     # also: --env prod
```

It creates `uid-hmac-key-{env}` (random, only if missing) and writes the key for each `--map ENVVAR=base-id` (default `GEMINI_API_KEY=gemini-api-key` and `ANTHROPIC_API_KEY=anthropic-api-key`; a key whose variable is unset keeps its existing version) into `<base-id>-{env}`, so `--env staging` and `--env prod` fill different secrets from the key in your shell. Re-running is a no-op unless a value changed.

### Pinning and rotating Cloud Run secrets

Supply a separately reviewed `TF_VAR_secret_versions` JSON object for each environment before running Terraform. Each key is a Cloud Run environment variable name. Each value is a positive Secret Manager version number for that project's secret. For example, this is the shape for a product environment with the default provider keys and Resend disabled. Replace the illustrative numbers with reviewed version IDs.

```bash
export TF_VAR_secret_versions='{"UID_HMAC_KEY":"21","GEMINI_API_KEY":"22","ANTHROPIC_API_KEY":"23","OPENAI_API_KEY":"24"}'
```

Product requires `UID_HMAC_KEY`, every configured `llm_secrets` or `stt_secrets` key and, when `resend_secret_wired` is true, `RESEND_API_KEY`. The API, worker and voice relay share the HMAC pin. The API and worker also share the Resend pin. Eval has its own [Terraform inputs](../../eval/infra/isolated-environment/README.md#plan-and-apply). Keep each map in operator configuration for its own environment. Use Secret Manager version metadata to confirm the IDs are enabled. Store and seed payloads separately.

1. For the first pin, select the existing intended versions to keep credentials and HMAC output stable. When rotating a credential, create and verify the replacement in the same project. Keep the prior Secret Manager version and underlying credential usable through the rollback window. A change to the HMAC payload changes log pseudonyms and eval deletion audit hashes.
2. Keep image releases paused during the change. Apply the complete version map together with `gcloud run services update --update-secrets` on every consumer (Terraform does not rewrite live secret refs, see Cloud Run ownership); Cloud Run rolls each service separately. For a shared pin, schedule a maintenance window and let in-flight work drain if consumers must change without overlap.
3. Verify the numbered references on the ready revisions and on every revision still receiving traffic. Product API traffic can be pinned to a previous release revision. Point all traffic at the intended revision before resuming releases. Verify the affected application flow and the matching versions on all consumers. Image workflows inherit the service's secret configuration and do not apply Terraform or read `TF_VAR_secret_versions`.
4. To roll back a pin, `gcloud run services update --update-secrets` the prior versions on every consumer together, and verify effective traffic again. A rollback to old revisions is safe only if they carry the same reviewed numeric version set for the intended rollback and those versions are still usable. An image rollback alone does not restore secret versions. Retire the superseded versions after traffic and in-flight work have moved and the rollback window has closed.

### Auth-email activation

Verification is sent by the API; password-reset requests enqueue a durable `reset-email` task and the worker generates the action link and sends through Resend. The API can also send a reset as a fallback if enqueueing fails. Both need the email settings and the same environment's Resend key. Identity Platform is per project, so each environment has its own user pool.

`resend_secret_wired` (a bool in `onolys/infra/<env>/terraform.tfvars`) gates the wiring: the API and worker `RESEND_API_KEY` secret reference, the worker email settings, the worker's `roles/secretmanager.secretAccessor` on `resend-api-key-<env>`, the custom role `workerAuthEmail_<env>` (only `firebaseauth.users.sendEmail`) and the API `roles/firebaseauth.admin` grant. It is `true` for staging and `false` for prod. A revision that references a secret with no version fails to start, so activate in order:

1. Create the secret shell only: `onolys/infra/tf.sh <env> apply -target=module.environment.google_secret_manager_secret.resend` (with `resend_secret_wired = false`).
2. The owner verifies the Resend sending domain, creates a sending-only key and seeds a version: `RESEND_API_KEY=<key> uv run onolys/infra/scripts/seed-secrets.py --env <env> --map RESEND_API_KEY=resend-api-key` (supply the value through the environment, never a command line, tfvars or plan). Confirm version metadata only.
3. Add the enabled `RESEND_API_KEY` version ID to `TF_VAR_secret_versions` and set `resend_secret_wired = true` in `onolys/infra/<env>/terraform.tfvars`, then `onolys/infra/tf.sh <env> plan`, review that only the IAM/role grants change, and apply. Terraform does not touch live env, so then wire the services: `gcloud run services update onolys-api-<env> onolys-worker-<env>` with `--update-secrets RESEND_API_KEY=resend-api-key-<env>:<version>` plus the email env (`APP_BASE_URL`, `EMAIL_FROM`) as `--update-env-vars`, one service per call.
4. Verify healthy api and worker revisions, effective traffic, verification delivery and queued reset delivery with an owner-controlled account.

## Deploy workflow guard (fork safety)

`deploy-staging.yml` runs after CI via `workflow_run`. That trigger's `branches: [main]` filter matches the head branch name, so a fork PR from a branch named `main` would match, and the deploy job would check out fork code with WIF access. The `build` job therefore requires `workflow_run.event == 'push'`, `head_repository.full_name == github.repository` and `head_branch == 'main'`; every other job `needs` it. The WIF `attribute_condition` in `onolys/infra/deployer.tf` only checks the repository; tightening it to a ref is a separate owner apply.

## LLM provider and model

Which provider, model and reasoning effort the text routes (evaluation LLM calls) use, and where to change them.

- **Default:** `config/{env}/routes.yaml` (baked into the image). Staging routes point at Claude (`anthropic/claude-sonnet-5-5`); prod is unchanged.
- **Override (staging):** set GitHub repo variables (Settings > Secrets and variables > Actions > Variables) `LLM_PROVIDER` (`anthropic`, `gemini`, or `openai`) and `LLM_MODEL` (a tier id listed in `config/models.yaml`, e.g. `claude-sonnet-5-5`, `gemini-4-neon`, `gpt-6.1-sol`), then re-run `deploy-staging` (or push to `main`). Set both or neither. Optionally set `LLM_EFFORT` to an exact lowercase effort supported by every effective text tier (`none`, `low`, `medium`, `high`, `xhigh`, or `max` where supported). Effort may be set independently of provider/model; empty values preserve the route defaults. `deploy-staging.yml` validates all three using the runtime loader before cloud authentication, image publishing or deployment, and passes only validated values to the api and worker services. Invalid pairs, unsupported efforts, whitespace and separators fail this preflight. Runtime loading also rejects invalid configuration (the api loads routes at startup but does not need provider keys). The voice relay does not load these routes.
- **Override (production):** set separate repository variables `PROD_LLM_PROVIDER`, `PROD_LLM_MODEL` and optional `PROD_LLM_EFFORT`, then dispatch `prod-deploy-prod` and approve the production and Hosting deployments. Provider/model must be paired; effort may be set alone if every effective prod text model supports it. The workflow still promotes the exact digest that ran on staging API, worker and voice; it does not rebuild. Before any production changes or approval, nonblank settings are checked by the promoted image's own runtime loader and `config/prod/routes.yaml`, using a trusted workflow-ref validator in an isolated container with no network, credentials or workspace mount. Unsupported pairs, efforts and older images that lack requested override support fail resolve. Only validated values reach prod API and worker, never voice. Staging's `LLM_*` repository variables do not control production.
- **Blank values and timing:** editing repository variables does not change running services; settings take effect on the next corresponding deployment. Clearing all three staging or production variables and deploying writes empty runtime overrides, restoring that image's checked-in route defaults. Production's all-blank LLM preflight avoids requiring the newer override API from historical images; all existing source/image configuration and staging-digest guards still apply, so sufficiently old releases missing `config/models.yaml` remain blocked. A prod version tag selects source/image provenance, not a snapshot of repository variables: a rollback uses the current `PROD_LLM_*` settings, so clear them to restore that image's defaults or choose values its catalog supports.
- **Provider, model and effort:** provider is the API vendor (`openai`, `anthropic`, `gemini`); model is the exact catalog tier ID within that provider (`gpt-6.1-sol`, for example); effort controls the model's supported reasoning effort. There is no fourth tier variable: `LLM_MODEL` / `PROD_LLM_MODEL` already contains the tier ID. For production OpenAI selection, use `PROD_LLM_PROVIDER=openai`, `PROD_LLM_MODEL=gpt-6.1-sol`, `PROD_LLM_EFFORT=medium`; keep staging's existing variable names for an independent staging selection. Provider credentials must be provisioned separately in each environment before selecting it; mounting a key does not change model selection.
- **Precedence (low to high):** `routes.yaml` < `MITI_MODEL_*` < `LLM_PROVIDER`/`LLM_MODEL` < `LLM_EFFORT` < preset overlay. Only the `cheap`, `mid` and `strong` routes are rewritten. Effort changes `extra_params.reasoning_effort`, preserving other extra parameters and token caps; presets apply last.
- **models.yaml:** the override reads `config/models.yaml`, found at `<ROUTES_FILE dir>/../models.yaml` (`/app/config/models.yaml` in the images; `MODELS_FILE` overrides the path). It is shipped in the api/worker image (`COPY config /app/config`) and the eval backend image (whitelisted in `eval/backend/Dockerfile.dockerignore`). `scripts/ci/check_config.sh` fails the build if it is missing in the repo or image.
- **Secret names:** `anthropic-api-key-staging` mounted as `ANTHROPIC_API_KEY` and `gemini-api-key-staging` as `GEMINI_API_KEY` on the worker (Terraform `llm_secrets`; prod uses `-prod`). Nothing to add in Terraform to switch between the two. The worker fails at startup if the key for the selected provider is missing.
- **Rollback (back to Gemini):** set `LLM_PROVIDER=gemini` and `LLM_MODEL=gemini-4-neon`, clear `LLM_EFFORT` or select a supported Gemini effort, then re-run `deploy-staging`. To drop all overrides, clear all three variables and re-run the deploy; routes.yaml applies again.
- **Cloud Run ownership:** Terraform owns each Cloud Run service shell, IAM, scaling and the initial env and secret refs; deploy workflows (and `gcloud run services update`) own the image and, after first create, the container env and secret refs. Every service ignores `template[0].containers[0].image` and `.env` (provider v6 models env as a set, so it is ignored whole). The [shared CI guard](../../scripts/ci/test_cloudrun_ownership.py) checks both fields for all five Terraform service resources across the product and eval modules. A Terraform plan or apply never rewrites live env (`GIT_SHA`, `LLM_*`, `SERVICE_URL`, `AI_*`, `SESSION_CAP_DAY`, secret refs). To change a secret pin or env value on a live service, deploy with `env_vars`/`flags` or run `gcloud run services update --update-secrets`/`--update-env-vars`; `secret_versions` only seeds a newly created service and gates required secrets, so a plan no longer shows a live secret ref set to `latest` or a wrong version; verify numbered refs on live revisions.
- **Operator tfvars:** each environment's non-secret inputs are committed in `onolys/infra/<env>/terraform.tfvars`. Secret values never enter tfvars.
- **Authorized sign-in domains:** `identity-config.py` adds the declared list and removes only `local.retired_authorized_domains` in `onolys/infra/identity.tf`. Firebase defaults and unlisted hosts (such as `onolys.com`) are never removed. To retire another host, add it to that list (and drop it from `authorized_domains`); use `--dry-run` to preview. Each environment project declares its own hosts.

### OpenAI runtime opt-in

`config/models.yaml` includes `gpt-6.1-sol` (low, medium, high, xhigh, max),
`gpt-6.1-terra` and `gpt-6-luna` (none, low, medium, high, xhigh, max).
Their picker default is medium. The existing route defaults remain active until a
per-run selection or deployment override is made. For a staging override, use
`LLM_PROVIDER=openai`, `LLM_MODEL=gpt-6.1-sol`, `LLM_EFFORT=medium` (or another supported
combination). Empty `LLM_EFFORT` preserves the route's current effort, rather than
selecting the catalog default.

Owner setup before live OpenAI execution: provide an existing Secret Manager secret
version and extend the environment's runtime secret map with `OPENAI_API_KEY`.
Add the key to `llm_secrets` (`-staging`/`-prod` suffix is added per environment). Keep the existing entries.
Follow the secret-shell, seed and deployment sequence below. Supply secret values
through the secure runtime provisioning process; do not put them in tfvars, Git,
CI variables, logs or examples. The committed maps deliberately retain their current
defaults so deployment does not depend on a new, unpopulated secret.

## Adding an LLM or STT provider

1. **tfvars line.** The committed default already holds the two shipped providers (`GEMINI_API_KEY = "gemini-api-key"` for the evaluation routes, `ANTHROPIC_API_KEY = "anthropic-api-key"` for the `claude` preset). For a further provider, in a `terraform.tfvars` (local, not committed) extend the map, keeping the default entries (shown here with the optional `OPENAI_API_KEY`):
   ```hcl
   llm_secrets = {
     GEMINI_API_KEY    = "gemini-api-key"
     ANTHROPIC_API_KEY = "anthropic-api-key"
     OPENAI_API_KEY    = "openai-api-key"
   }
   ```
   STT keys go in `stt_secrets` (empty by default; Google STT uses the worker service account, not a key). The tfvars are committed in `onolys/infra/<env>/terraform.tfvars` (edit both `onolys/infra/staging/` and `onolys/infra/prod/`). The value is the BASE id; the module creates one secret shell named `<base>-<env>` per env. Create the secret shell first with a `-target` apply. Seed it before reviewing the full plan for the worker's new accessor binding and numbered reference.
2. **Seed the value** per env, with that env's own key: `GEMINI_API_KEY=<staging key> uv run onolys/infra/scripts/seed-secrets.py --env staging` (the default map covers Gemini and Anthropic; for another provider add `--map ENVVAR=base-id` and pass every `--map` you want checked), then the same with the prod key and `--env prod`. Pass every `--map` you want checked; unset variables keep their existing version.
3. **Pin and apply.** Add the enabled version ID for the new key to that environment's `TF_VAR_secret_versions` map. Review and apply Terraform (IAM and secret shell), then `gcloud run services update onolys-worker-<env> --update-secrets <ENVVAR>=<secret>:<version>`, before releasing a route that uses it.
4. **Route.** Add a route (or preset) in `config/{staging,prod}/routes.yaml` (or in `routes-base.yaml` to share it) with `litellm_id: <provider>/<model>` and `api_key_env: <ENVVAR>` (the map key; shipped routes use `GEMINI_API_KEY`). For STT, add a provider under `providers:` in `config/stt_providers.yaml`, then point `default`, `by_language` or a preset's `stt` at it.
5. **Ship.** Merge the route or provider change after the Terraform rollout. The image release inherits the numbered reference from the service. CI fails if a config file is missing for an env.

## Runbook: a user reports a failed session

The failed session card shows the **session id** as its Reference. All app logs are one JSON line per event on Cloud Run stdout (Cloud Logging `jsonPayload.*`); lines carry ids and codes, never content. Fields, the link template and the `error_code` details are in [logging.md](logging.md).

1. **Open the session trail** (Logs Explorer, project `onolys`; both envs share it): `jsonPayload.session_id="<session id>"`, or the link template in [logging.md](logging.md#reference). Add `resource.labels.service_name=("onolys-api-prod" OR "onolys-worker-prod")` to pick the env. Sort ascending to read in order; for one run add `jsonPayload.run_id="<rid>"`.
2. **Find the failure:** add `jsonPayload.status="failed"`. Read `error_code`, `exc_class`, `step`, `code_version` (deployed sha). For a provider error read the `llm_provider_error` line just before it (`http_status`, `error_type`, `provider_error`).
3. **Errors with no session** (Settings cards, API-only calls) show a `request_id` instead: `jsonPayload.request_id="<id>"`.
4. **Match the `error_code`** below, fix or advise, then tell the user what the code says: Try again (transient), start a new session (`permanent_internal`) or upload a different file (`user_file`).

Verified 2026-11-20 against the task-10 test lines (staging, `error_code t10_test`, written for the alert check) through the REST API `POST https://logging.googleapis.com/v2/entries:list` with body `{"resourceNames":["projects/onolys"],"filter":"jsonPayload.request_id=\"t10b-1795181702\"","orderBy":"timestamp desc"}`: it returned the one `onolys-worker-staging` line (`status failed`, `session_id synthetic`, `step test`); the filter `jsonPayload.session_id="synthetic"` returned that line plus the `onolys-api-staging` one (`request_id t10-1795181472`); the alert filter (`resource.type="cloud_run_revision"`, service name in the two staging services, `jsonPayload.status="failed"`) matched both.

Alerts (prod always on; staging only with `staging_alerts=true`): an email for each `status="failed"` line (at most one per 5 min) and for more than 5 api 5xx responses in 5 min. The email channel needs its verification click.

### Slow or stuck transcription

The Chirp 3 STT configuration uses `provider: google`. The worker passes a storage URI for the canonical FLAC and includes the recording duration when known.

`transcribe` logs `stt_started` (`stt_operation` = the Chirp operation name) and every poll logs `stt_poll` (`poll_n`, `elapsed_s`, `stt_operation`, `outcome` pending|ready). Trail: `jsonPayload.session_id="<sid>" jsonPayload.event=("stt_started" OR "stt_poll")`; look the operation name up in the Speech-to-Text v2 operations API to see Chirp's own state.

Limits: the poll cap is `clamp(STT_CAP_FACTOR x audio seconds, STT_CAP_MIN_S, STT_TIME_LIMIT_S)` (defaults 3, 300 s, 1200 s; stored on the step as `stt_limit_s`), counted from when the session entered `transcribing`), then `transcription_failed`. The first delivery holds a short submission lease on the step (`stt_start_owner`, `stt_start_until`): a delivery that dies before storing the handle is recovered after the lease expires, under a `{sid}-recover-{owner}` task, instead of submitting twice. Each poll queues the next poll before it asks Chirp, so a poll that dies cannot stop the chain; a failed enqueue answers 5xx (Cloud Tasks retries the same poll) and, on the last attempt, fails the session. There is no scheduler. If a chain still stops, the session is failed on the next `GET /v1/sessions/{id}` or list call once `updated_at` is older than cap + 60 s (`session_stale` log line, `status=failed`, `exc_class=StaleSession`); the web app does not poll, so the session shows `transcribing` until something reads it through the API.

### `error_code` table

The code in the failed log line is the public code `to_public` (`api/src/onolys_api/adapters/error_map.py`) gives; the same code is in the session status and the error card. All codes: `onolys/api/src/onolys_api/errors.py`, schema `docs/contracts/public/public-error-response.schema.json`.

| `error_code` | Meaning | Usual fix |
|---|---|---|
| `upstream_unavailable` | LLM or STT provider failed or timed out (retryable; one retry is automatic) | Check Google (Gemini) / Anthropic status; check the worker has its secret ref and a valid key (`GEMINI_API_KEY`); user presses Try again shortly (at most 3 times) |
| `transcription_failed` | A non-transient STT error (a transient one stays `upstream_unavailable`) | Ask for a different file; look at `exc_class` (`SttProviderError`); check `config/stt_providers.yaml` and the STT service agent's bucket access |
| `no_speech` | No usable speech found | Nothing to fix; user uploads another recording |
| `speakers_not_separated` | Diarization could not separate speakers | Nothing to fix; another recording |
| `deadline_exceeded` | Run exceeded its time limit (retryable) | Run again; if repeated check the provider's latency and worker timeout (900 s) |
| `rate_limited` | Provider or API rate limit | Wait; if frequent lower load or raise the provider tier, then `worker_max_instances` |
| `invalid_parameters` | Engine rejected the input (`InputError`) | Not an outage; see the session input; fix the request |
| `internal_error` | Anything else (pack error, unexpected exception, test fixture miss) | Read `exc_class`, then the trail; likely a bug or bad config (routes file, missing secret); roll back if it started with a deploy |
| `daily_cap_reached` | Per-user session day cap (`SESSION_CAP_DAY`, 10) or concurrent-run limit (HTTP 429, `period=day`) | Expected; raise the cap for one user in the console (Per-user limits) or the default via `SESSION_CAP_DAY` |
| `interview_cap_reached` | Per-user AI interview day cap (`AI_CAP_DAY`, 5) (HTTP 429, `period=day`) | Expected; raise for one user in the console or the default via `AI_CAP_DAY` |

Other public codes (`unauthenticated`, `not_found`, `invalid_state`, `conflict`, `unsupported_audio`, `audio_too_large`, `audio_too_long`, `audio_unreadable`, `rating_invalid`, ...) are returned to the client as 4xx and are not `status=failed` lines. A rise in 5xx without `failed` lines: filter `httpRequest.status>=500` on `onolys-api-{env}`.

### Rollback

Release = dispatch `deploy-prod` with `sha` empty (promotes the commit staging runs now) or a specific `sha`. Every successful deploy is tagged `prod-<UTC date>.<n>` (annotated tag on the promoted commit, message has sha, image digest, run URL) by the final `tag` job; rollbacks are tagged too, and only after the healthz smoke passes. The newest `prod-*` tag = last fully successful deploy, unless the tag job warned (see "If the prod tag is missing"); to undo a bad release, roll back to the tag before it. After a failed run prod may be mixed (check `/v1/healthz` `code_version` or the revisions' `GIT_SHA`). Rollback = dispatch `deploy-prod` with `version=<prod tag>`; it redeploys the API, worker, voice, web app and Rules from that tag's commit. Hosting routing and security headers follow the reviewed workflow revision that runs the rollback. `v*` = optional human release trigger; `prod-*` = bot record of each successful deploy; roll back only by `prod-*` version or `sha`.

If a deploy (including a rollback) succeeds but its `tag` job fails or warns, prod is on the new commit but untagged (the newest `prod-*` tag is then stale until the tag is pushed by hand): check `/v1/healthz` `code_version` for what is really live. While the tag is missing, pick the rollback target from `/v1/healthz` `code_version` or the run summary and roll back by `sha=` (the same resolve checks apply as for `version`).

**If the prod tag is missing:** the `tag` job only warns (job stays green) when GitHub refuses the push with "without `workflows` permission". That happens when the promoted commit's `.github/workflows/*` differ from `main` (e.g. a workflow PR merged after the staging deploy, or a rollback to an older version); no `GITHUB_TOKEN` permission allows it. Prod is already deployed. The warning and the run summary give the commit, suggested tag, image and run URL. Tag by hand with a git identity that may push workflow files (SSH remote, or `gh auth refresh -s workflow` for HTTPS): pick the next free number from `git ls-remote --tags --refs origin 'prod-<UTC date>.*'`, then `git tag -a <tag> <sha> -m "prod deploy <tag>" -m "commit: <sha>" -m "image: <image>" -m "run: <run url>"` and `git push origin refs/tags/<tag>`. Automating this with a token is parked in draft PR #72.

List prod versions: `git ls-remote --tags --refs --sort=-v:refname origin 'prod-*' | head`.

Actions > prod-deploy-prod > Run workflow > `version` = e.g. `prod-2026-11-21.1` (or `sha` = the full 40-char commit; set one, not both; empty both promotes the commit staging api runs now). The commit must have been built by `deploy-staging` (image tagged with that sha in Artifact Registry), and that image (the tag's index digest or one of its platform digests) must have run on both staging api and staging worker with `GIT_SHA=<sha>`, otherwise `resolve` fails ("never ran on ... deploy it to staging first"). Approve the `production` and `production-hosting` deployment reviews. After it finishes, the prod revisions carry `GIT_SHA=<sha>`, and `code_version` in new log lines shows it. The `prod-*` tags cannot trigger `deploy-prod` (they do not match `v*`, and tags pushed with `GITHUB_TOKEN` trigger nothing). Firestore data is not rolled back. The `resolve` job holds staging deployer credentials, so it never executes code from the target sha: the config guard (`check_config.sh`, source tree and `--image`) is the workflow ref's copy, taken before the checkout and run with an empty environment (`env -i`) against the target tree as data, and the matcher runs as `python3 -I`.

### Prod promotion + rollback drill (2026-11-21)

**(a) Promotion, run 44922391380.** Promoted `096e3edde31fe4134cb588c092201691bf774a83`; production review approved; all jobs passed (resolve, rules, web, deploy-api, deploy-worker, smoke, tag) in ~4.5 min.

- Prod api revision `-00003-brc`, worker `-00004-nh4`, `GIT_SHA` `096e3ed`.
- Prod api digest equals staging: `sha256:88045a94675bc4417eed09e22acf5647bc8d408b192a5750845f02e758580c9f`.
- Healthz `https://onolys-app.web.app/v1/healthz` returned 200, `code_version` `096e3ed`.
- Tag created: `prod-2026-11-21.1`.

**(b) Rollback, run 44922869893.** Rolled back to `205a03fa48aa2a43416d8be1dacd130a9a20d9a0`. Deploys and smoke passed:

- api `-00004-hjw`, worker `-00005-96t`, `GIT_SHA` `205a03f`.
- Digest `sha256:ff0fad588e301b216d548b2dcd0214da70f190ab5ced8149a75b16c0980f07c9`; healthz 200.
- The `tag` job FAILED: "refusing to allow a GitHub App to create or update workflow .github/workflows/ci.yml without workflows permission". Cause: the shallow checkout in the tag job made the push upload the old commit's objects (including the workflow file). Fix is in PR #42 (full history checkout).
- Prod currently runs `205a03f`, untagged.

**(c) Roll-forward by tag: not run.** Deferred by the owner (2026-11-21). To finish later: merge #42, dispatch `deploy-prod` with `version=prod-2026-11-21.1` (expect a new tag), then a blank dispatch for the main head.

**Earlier failed attempts** (nothing deployed by either): 44914754450 (checkout deleted the creds file, fixed in #40); 44918021819 (index digest vs platform digest mismatch, fixed in #41).

### Open-until-measured items (Task 15)

**(a) Worker `max-instances`: KEEP 3 (prod and staging).** Evidence: the Anthropic rate tier (owner step 7a) is not recorded anywhere (`docs/implementation/infra-staging-first-apply.md`: "unknown, owner to confirm"). SP09 measured N=1 only: no back-off, every run 1 attempt, 42-68 s to `report_ready` (default preset, 8,486 in / 1,303 out tokens); N=6 parallel is not measured; no real prod runs exist yet. Worker memory is not a constraint (`validate` peak 0.23 of 2 GiB). Decision: `worker_max_instances` stays 3, so the queue cap stays 6 (2 x 3). To raise: once the tier is confirmed and an N>1 staging run shows no 429 / back-off, set `worker_max_instances` (tfvar); the dispatch cap follows as 2 x new max, then confirm `maxConcurrentDispatches` with the Cloud Tasks API.


**(b) Hosting `/v1` pass-through: SP09's acceptance, referenced only.** `staging-e2e.md` Task 11(a): Hosting forwards `Authorization`, `/v1` not cached (`no-cache`, no `HIT`/`Age`), AC11 there. Spot check today: `/v1/healthz` returns 200 through `app.onolys.com`, `onolys-app.web.app` and `onolys-app-staging.web.app`.

### Owner confirmations (2026-11-21)

- AC10 prod alert email ARRIVED: "[ALERT - No severity] Onolys failed step/run (prod)" for `onolys-worker-prod` revision `onolys-worker-prod-00005-96t` (Google Cloud Alerting, 11:53 local). AC10 fully met.
- Worker `max-instances`: keep 3 (owner decision).
- Unmanaged budget `onolys`: keep (owner decision).

### Needs the owner

- Anthropic rate tier (step 7a) if `worker_max_instances` is ever raised (currently kept at 3).
- Merge PR #42 (tag job fix); then the deferred roll-forward-by-tag drill if wanted.
