# Isolated eval project

Eval runs in GCP project `onolys-eval` (project number `976672392004`), with
Terraform state at `gs://onolys-eval-tfstate/environment`. The Terraform root
is `infra/isolated-environment/` and accepts only this project. The
`github_repository` input defaults to `Onolys/onolys`, which the deployer
Workload Identity Federation binding trusts. The general deploy identity is limited to
`.github/workflows/eval-deploy.yml` on `main` in the `eval` GitHub environment. The
protected `eval-hosting` environment has a separate Hosting publisher. The site serves `onolys-eval-app.web.app` and `eval.onolys.com`.
[Terraform reference](../../../eval/infra/isolated-environment/README.md)

## Runtime and data

`deploy-eval` builds `backend/Dockerfile` once and deploys the same image
digest and `GIT_SHA` to `onolys-worker-eval` and `onolys-eval-backend-eval`.
The public backend uses Firebase sign-in and the email allowlist. Cloud Tasks
and Cloud Scheduler send OIDC-authenticated work to the worker, which is
private under Cloud Run IAM. Cloud Scheduler calls `/tasks/sweep` for bounded
stale-work reconciliation. [API routes and settings](../reference/backend-api.md)

Both services use `ENV=staging` and load routing and transcription
configuration in `config/staging/`. The shared `onolys-api` runtime accepts
`local`, `test`, `staging` and `prod`, with `staging` for deployed non-production
services. Terraform sets `MAX_PER_PROVIDER` on both services and defaults to two
in-flight eval cells per provider. Both services
mount matching numbered versions of `ALLOWED_EMAILS` and `UID_HMAC_KEY`. The
worker mounts provider credentials from the Terraform-owned `llm_secrets` and
`stt_secrets` maps of Secret Manager IDs. The operator supplies the eval
`TF_VAR_secret_versions` map before applying Terraform.
[Version inputs and rollout](../../../eval/infra/isolated-environment/README.md#plan-and-apply)
[Runtime configuration](../../../eval/infra/modules/environment/services.tf)

Eval uses the Firebase project's `(default)` Firestore database with
server-side access through the Admin SDK. Runtime identities have read
access to the Terraform-managed dataset bucket. When using an external
`datasets_source_bucket`, the bucket owner grants read access to both
runtime identities. Recordings and result artifacts use `AUDIO_BUCKET`.

## Runtime logging

The backend and worker send structured JSON to stderr. An event such as
`tick_enqueue_failed` includes the eval run ID, exception class and release commit.
The log handler keeps allowlisted diagnostic fields and suppresses provider
messages, exception text, tracebacks, and request metadata attached to app log
records. Uvicorn errors use the same handler. The deployed server disables
Uvicorn access logs.
[Eval log policy](../../../eval/backend/src/onolys_eval_backend/logs.py) ·
[Shared logging filters](../../../onolys/api/src/onolys_api/log_privacy.py)

## Release configuration

Set these GitHub repository variables for the eval workflow.

| Variable | Value |
|---|---|
| `EVAL_GCP_PROJECT` | `onolys-eval` |
| `EVAL_WIF_PROVIDER` | Workload Identity Federation provider resource name |
| `EVAL_DEPLOYER_SA` | Deployment service account email |
| `EVAL_HOSTING_SITE` | Eval Firebase Hosting site ID |
| `EVAL_HOSTING_WIF_PROVIDER` | Terraform output `hosting_wif_provider` |
| `EVAL_HOSTING_SA` | Terraform output `hosting_publisher_email` |
| `EVAL_VITE_FIREBASE_API_KEY` | Eval Firebase web app API key |
| `EVAL_VITE_FIREBASE_AUTH_DOMAIN` | Eval Firebase web app auth domain |
| `EVAL_VITE_FIREBASE_APP_ID` | Eval Firebase web app ID |

`GCP_REGION` defaults to `us-central1`. The workflow admits only current
`main` with a successful push CI run for the exact commit. It checks that
the `(default)` database and both services have the expected runtime
configuration, then deploys the Firestore rules and indexes. The workflow
lists composite indexes in the database selected by `eval/firebase/firebase.json`
and waits up to five minutes for every declared composite index to reach
`READY`. It matches the collection, query scope and ordered field definition.
The worker and backend rollout starts only after the check passes. The SPA
build checks out that exact SHA and uses the new backend URL and the eval
Firebase app. It runs without OIDC or a deployment environment. The protected
Hosting job validates the build artifact and publishes its static output with
the reviewed Hosting policy and an exact backend origin in the CSP. If the
index check times out, inspect the reported index states and
rerun the release after Firestore finishes building the indexes. Manual
dispatch uses the same release checks.
[Deployment workflow](../../../.github/workflows/eval-deploy.yml)

When releasing a backend that adds a composite index, the release operator
must apply the Firestore indexes first and verify that the new indexes are
ready before deploying the backend. Firestore builds indexes asynchronously
after it accepts the index definitions.
[Eval index definitions](../../../eval/firebase/firestore.indexes.json)

The deployment workflow owns `GIT_SHA` for both services.
`onolys/infra/scripts/live-tfvars.py eval` reads it from the deployed backend via
Application Default Credentials and writes the ignored
`infra/isolated-environment/live.tfvars`. Generate that file before each
Terraform plan or apply. Keep the operator's `environment-eval.tfvars` free
of `git_sha`. [Terraform commands](../../../eval/infra/isolated-environment/README.md#plan-and-apply)

## Hosting cutover (owner)

1. Create `eval-hosting` with required reviewers and a custom deployment policy allowing only the `main` branch.
2. Review and apply the eval Terraform plan. It provisions the publisher in its own `github-hosting` pool, restricts the general deployer to the `eval` environment and removes that deployer's Hosting administration. The CLI publisher has project-level Firebase Hosting administration, API Keys Viewer and Service Usage Consumer. The release workflow selects the configured eval site.
3. Set `EVAL_HOSTING_WIF_PROVIDER` and `EVAL_HOSTING_SA` from the outputs. Preflight checks the variable shape and the GitHub environment before building the backend image.
4. Enable the eval release workflow only after the eval project, secrets and deployment settings are reviewed. On the first authorized release, verify index readiness, approve `eval-hosting`, and confirm the anonymous API and Hosting CSP smoke checks pass.

## Eval accounts

Create verified email/password users in the eval project with
`eval/infra/scripts/create-test-user.py --email tester@example.com`. The script
prompts for a password, supports `--generate`, and requires `--update` to
reset an existing account. Seed the comma-separated `ALLOWED_EMAILS` value
with `onolys/infra/scripts/seed-secrets.py --env eval --allowlist`, which writes to
`eval-allowed-emails-eval`. Share account credentials out of band.
[Operator scripts](../../../eval/infra/scripts/)
