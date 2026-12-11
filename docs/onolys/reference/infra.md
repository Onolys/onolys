# Product infrastructure

**Audience:** maintainers and cloud operators.

Staging uses the `onolys-staging` project. Production uses `onolys`. Each environment selects its own Terraform backend and variables. Firebase Hosting routes `/v1` to the API service. Firestore stores session and status records, Cloud Storage holds recordings and artifacts, and Cloud Tasks delivers background work. The browser can read its own session status document under the product Firestore rules. [Terraform root](../../../onolys/infra/README.md) · [Hosting routes](../../../onolys/web/firebase.json) · [Firestore rules](../../../onolys/firebase/firestore.rules)

## Environments

Each environment is its own Google Cloud project with its own database, buckets, queue and users. Nothing is shared between them.

| | prod | staging | eval | local |
| --- | --- | --- | --- | --- |
| GCP project | `onolys` | `onolys-staging` | `onolys-eval` | `demo-onolys` (emulators only, no cloud) |
| Hosting site | `onolys-app` | `onolys-staging-app` | `onolys-eval-app` | none |
| URL | app.onolys.com | onolys-staging-app.web.app | eval.onolys.com | `localhost` |
| Cloud Run services | `onolys-api-prod`, `onolys-worker-prod`, `onolys-voice-prod` | `onolys-api-staging`, `onolys-worker-staging`, `onolys-voice-staging` | `onolys-eval-backend-eval`, `onolys-worker-eval` | none |
| Session bucket | `onolys-prod-sessions` | `onolys-staging-sessions` | `onolys-eval-sessions` (datasets in `onolys-eval-datasets`) | local files |
| Terraform state bucket | `onolys-tfstate` (prefix `infra`) | `onolys-staging-tfstate` (prefix `environment`) | `onolys-eval-tfstate` (prefix `environment`) | none |
| MITI scoring model (LLM) | Claude Sonnet 5.5 | Claude Sonnet 5.5 | chosen per run in the eval site | stub providers |
| api instances (min to max) | 1 to 10 | 0 to 3 | 0 to 3 | none |

The staging and prod scoring routes come from [`onolys/infra/staging/routes.yaml`](../../../onolys/infra/staging/routes.yaml) and [`onolys/infra/prod/routes.yaml`](../../../onolys/infra/prod/routes.yaml), laid over [`routes-base.yaml`](../../../onolys/infra/routes-base.yaml). A deploy can override it with the repository variables `LLM_PROVIDER`, `LLM_MODEL` and `LLM_EFFORT` (staging) or `PROD_LLM_*` (prod); see [LLM provider and model](#llm-provider-and-model). Local uses the Firebase emulators and fixture providers ([local setup](../testing/local-setup.md)). Eval's own text routes are picked per launch ([eval launches](../../eval/concepts/combos-and-runs.md)).

Sources: [prod values](../../../onolys/infra/prod/terraform.tfvars), [prod state](../../../onolys/infra/prod/backend.hcl), [staging values](../../../onolys/infra/staging/terraform.tfvars), [staging state](../../../onolys/infra/staging/backend.hcl), [eval values](../../../eval/infra/eval/terraform.tfvars), [eval state](../../../eval/infra/eval/backend.hcl), [Hosting site map](../../../onolys/web/.firebaserc), [eval custom domain](../../../eval/infra/identity.tf), [eval scaling](../../../eval/infra/modules/environment/services.tf).

## Request path

The browser talks to the API. Cloud Tasks runs validation, transcription, clinician detection and scoring as separate worker tasks. The 15-second polling interval applies to speech-to-text provider checks. When transcription finishes, the worker queues clinician detection without that polling delay. [Worker task kinds](../../../onolys/api/src/onolys_api/tasks/handlers.py) · [Transcription polling](../../../onolys/api/src/onolys_api/transcription/transcribe.py)

```mermaid
flowchart LR
    Browser["Browser"] -->|"/v1 requests"| Hosting["Firebase Hosting"]
    Hosting -->|"rewrite /v1/** to Cloud Run"| Api["api service"]
    Api -->|"enqueue a step"| Tasks["Cloud Tasks steps-env"]
    Tasks -->|"HTTP call with service-account token"| Worker["worker service"]
    Api -->|"sessions, signed upload URLs"| Data["Firestore + session bucket"]
    Worker -->|"results, progress, files"| Data
    Worker -->|"transcribe, identify clinician, score"| Providers["Speech-to-Text and LLM providers"]
    Browser -.->|"listens to session_status"| Data
    Browser -->|"wss practice interview"| Voice["voice service"]
    Voice -->|"live audio"| Gemini["Gemini Live on Vertex AI"]
```
Source: [Hosting rewrite and CSP](../../../onolys/web/firebase.json), [service definitions](../../../onolys/infra/modules/environment/services.tf), [voice service](../../../onolys/infra/modules/environment/voice.tf), [queue and sweep](../../../onolys/infra/modules/runtime-core/main.tf) and [Firestore rules](../../../onolys/firebase/firestore.rules).

## Cloud Run services

Cloud Run is Google's service for running a container as a web service. Google adds and removes copies (instances) as traffic changes, and you pay for use. Onolys builds one image and starts it three ways. The `SERVICE_MODE` setting picks the role ([`app.py`](../../../onolys/api/src/onolys_api/app.py)); `combined` runs api and worker together and is only for local runs.

| Service | Who calls it | Timeout | CPU and memory | Requests per instance | Instances |
| --- | --- | --- | --- | --- | --- |
| api | Browsers (public) | 60 s | 1 CPU, 1 Gi | 80 | `api_min_instances` to `api_max_instances` |
| worker | Only Cloud Tasks and Cloud Scheduler (`INGRESS_TRAFFIC_INTERNAL_ONLY`) | 900 s | 2 CPU, 2 Gi | `worker_concurrency` (2) | 0 to `worker_max_instances` (3) |
| voice | Browsers over WebSocket (practice interview) | 3600 s | 1 CPU, 1 Gi, CPU always on | 10 | 0 to `voice_max_instances` (3) |

The worker is separate because the API must reply in seconds, while transcription and LLM coding take minutes. The API puts a job on the Cloud Tasks queue `steps-<env>`, and the queue calls the worker. The queue sends at most `worker_concurrency` times `worker_max_instances` jobs at once, retries a failed job once, and starts at most 5 jobs per second. Voice keeps its CPU on between requests because the socket moves audio continuously. Eval has the same split: a public backend (60 s, 1 CPU, 1 Gi, 20 requests per instance) and a private worker (900 s, 2 CPU, 2 Gi, 2 requests per instance, up to 4 instances). [Service definitions](../../../onolys/infra/modules/environment/services.tf) · [Voice service](../../../onolys/infra/modules/environment/voice.tf) · [Queue](../../../onolys/infra/modules/runtime-core/main.tf) · [Eval services](../../../eval/infra/modules/environment/services.tf)

## Scaling and cost

`min` and `max` are the instance count limits. Max is a ceiling that also caps spend. Cloud Run starts another instance when the requests in flight per instance pass the "requests per instance" setting, or when CPU is high ([how Cloud Run scales](https://cloud.google.com/run/docs/about-instance-autoscaling)).

- **Prod api, min 1.** One instance always stays ready, so the first visitor never waits. It is billed all day. The API runs with `cpu_idle = true` (CPU only while handling a request), so an idle instance is billed at Cloud Run's lower idle rate.
- **Staging and eval, min 0.** They scale to zero and cost nothing when unused. The first request after a quiet period starts an instance, which takes a few seconds. The web app shows "Starting the server…" when a first request is still pending after 2 seconds. The eval site uses the same shared component.
- **Worker and voice, min 0.** They run only while there is work.

Sources: [`api_min_instances` defaults](../../../onolys/infra/modules/environment/variables.tf), [prod values](../../../onolys/infra/prod/terraform.tfvars), [staging values](../../../onolys/infra/staging/terraform.tfvars), [slow-start notice](../../../onolys/web/src/design-system/components/slow-start.tsx), [eval screens using it](../../../eval/web/src/Root.tsx).

## Terraform: state, roots and modules

Terraform is a tool that reads files describing cloud resources and creates them. It remembers what it made in a **state file**, kept in a Cloud Storage bucket, and compares that file with your files on the next run.

Each environment has a folder with three small files:

| File | What it holds |
| --- | --- |
| `terraform.tfvars` | The values for that environment: project, bucket names, instance limits, allowed origins. |
| `backend.hcl` | Which bucket and prefix store that environment's state. |
| `routes.yaml` | The LLM routes baked into the image (product only; eval uses the product staging file). |

Product folders are `onolys/infra/prod/` and `onolys/infra/staging/`. The eval folder is `eval/infra/eval/` (`terraform.tfvars` and `backend.hcl`).

A **module** is a reusable group of resources. It never runs by itself. A **root** calls modules with one environment's values.

```mermaid
flowchart LR
    Owner["Operator: tf.sh env plan or apply"] -->|"selects env folder"| Root["Root: onolys/infra or eval/infra"]
    Files["env folder: terraform.tfvars, backend.hcl"] -->|"values and state location"| Root
    Root -->|"calls with env values"| Env["modules/environment"]
    Env -->|"calls"| Core["modules/runtime-core"]
    Core -->|"creates"| Res["Firestore, session bucket, queue, scheduler, service accounts"]
    Env -->|"creates empty service shells"| Run["Cloud Run services"]
    Root -->|"saves what it made"| State["State bucket"]
    CI["CI deploy workflows (never Terraform)"] -->|"image, env vars, rules, Hosting"| Run
```
Source: [wrapper](../../../onolys/infra/tf.sh), [product root](../../../onolys/infra/main.tf), [product environment module](../../../onolys/infra/modules/environment/main.tf), [eval root](../../../eval/infra/main.tf), [eval environment module](../../../eval/infra/modules/environment/main.tf), [shared core module](../../../onolys/infra/modules/runtime-core/main.tf), [prod CI](../../../.github/workflows/prod-ci.yml) and [staging deploy](../../../.github/workflows/prod-deploy-staging.yml).

The product root `onolys/infra/` calls `modules/environment`, which calls `modules/runtime-core`. The eval root `eval/infra/` calls its own `eval/infra/modules/environment`, which calls the same product `runtime-core`. Each environment applies `runtime-core` once in its own project, so each one has its own Firestore `(default)` database, session bucket, Cloud Tasks queue `steps-<env>`, Cloud Scheduler job `sweep-<env>` and service accounts.

## Who changes what

| Part | Changed by | How |
| --- | --- | --- |
| Terraform-managed resources (service shells, IAM, database, buckets, queue, scheduler, secret shells, identity settings) | An operator, by hand, for prod, staging and eval | `onolys/infra/tf.sh <prod\|staging\|eval> <plan\|apply>` |
| Terraform checks | CI | `terraform fmt`, `validate` and `test` only. No workflow runs `apply`. |
| Container image and live Cloud Run settings | CI deploy workflows | [Release flow](../implementation/release-flow.md) |
| Firestore rules and indexes, Hosting content | CI deploy workflows | Same workflows |
| Secret values | An operator | [Secrets](#secrets) |

**Placeholder image.** A Cloud Run service cannot exist without an image, so Terraform creates each service with the public sample image `us-docker.pkg.dev/cloudrun/container/hello` (`placeholder_image`). The first deploy replaces it. Terraform ignores later changes to the image and environment, so it never undoes a deploy. [Placeholder variable](../../../onolys/infra/modules/environment/variables.tf) · [Ignored fields](../../../onolys/infra/modules/environment/services.tf) · [Terraform wrapper](../../../onolys/infra/tf.sh) · [Product CI](../../../.github/workflows/prod-ci.yml) · [Eval CI](../../../.github/workflows/eval-ci.yml)

## Cloud Run ownership

The product has separate Cloud Run API, worker and voice services. Terraform creates the services and manages infrastructure such as IAM and storage. After creation, the service template lifecycle leaves images, environment variables and secret references under deployment or operator control. Use the environment wrapper to select the correct state and inputs for a Terraform operation. [Service definitions](../../../onolys/infra/modules/environment/services.tf) · [Voice service](../../../onolys/infra/modules/environment/voice.tf) · [Terraform wrapper](../../../onolys/infra/tf.sh)

The staging workflow admits the current main commit with successful CI for that exact commit before building and deploying the selected scope. Staging uses the `staging` GitHub environment and deploys without reviewer approval. The production workflow promotes an image digest that ran in staging and runs on manual dispatch from `main`. Cloud Run, Firestore and Hosting release jobs share the `production` GitHub environment and one required review. The production web build runs without cloud deployment credentials, and the Hosting publisher verifies its artifact before publication. Each destination's deploy jobs use its own project's deployer identity. [Staging workflow](../../../.github/workflows/prod-deploy-staging.yml) · [Production workflow](../../../.github/workflows/prod-deploy-prod.yml) · [Deployer configuration](../../../onolys/infra/deployer.tf)

## LLM provider and model

Staging uses the `LLM_PROVIDER`, `LLM_MODEL` and `LLM_EFFORT` repository variables. Production uses `PROD_LLM_PROVIDER`, `PROD_LLM_MODEL` and `PROD_LLM_EFFORT`. Set the provider and model together. Use a tier ID from the model catalog for the model value. You can set effort on its own when every effective text route supports it. Blank values clear overrides on the next deploy. Both workflows pass the validated settings to the API and worker. The route loader applies presets last. [Staging routes](../../../onolys/infra/staging/routes.yaml) · [Production routes](../../../onolys/infra/prod/routes.yaml) · [Model catalog](../../../onolys/infra/models.yaml) · [Route precedence](../implementation/llm-client.md)

### Failed model output in staging and Eval

The shared deploy workflow sets `LOG_FAILED_MODEL_OUTPUTS=true` for the staging and Eval services. Both use the `ENV=staging` profile, which the engine also requires. With the flag absent or false, or in any other profile, the capture is disabled.

Search Cloud Logging for `jsonPayload.event="model_output_failed"`. Each entry carries the model, engine step or request unit, attempt, failure reason, and the run identifiers available on that request. The `model_output` field carries the rejected reply when the provider client made it available. For replies that span several entries, group by `diagnostic_id` and join `model_output` in `output_part` order.

Capture applies to all staging and Eval runs. A reply can contain conversation excerpts. Logs carry no separate prompt, transcript, or request headers, and the capture redacts known provider credentials. Provider SDK validation can fail before the reply is available. [Deploy workflow](../../../.github/workflows/_deploy-cloudrun.yml) · [Reply diagnostics](../../../onolys/engine/src/onolys_engine/implementation/llm/failure_log.py)

Staging validates the variables before cloud authentication. Production validates nonblank settings against the promoted image before deploying. A production rollback uses the current production variables. Clear them before dispatch if you want the selected image's route defaults. [Staging workflow](../../../.github/workflows/prod-deploy-staging.yml) · [Production workflow](../../../.github/workflows/prod-deploy-prod.yml) · [Validator](../../../scripts/ci/validate_staging_llm.py)

## If the prod tag is missing

The tag job runs after the production deployment and smoke check. It warns if GitHub refuses the tag push because of workflow permissions. The production deployment is already live. Check `/v1/healthz` for `code_version`, which identifies the API commit in service. Use the production run summary for the deployed commit, suggested tag, image digest, run URL and manual tagging commands. Check `git ls-remote --tags --refs origin 'prod-*'` for the next free tag number and follow those commands with an identity that has permission to push the tag. To select a release in a rollback while its tag is missing, dispatch the production workflow with that release's full commit SHA. [Production workflow](../../../.github/workflows/prod-deploy-prod.yml)

## Session storage cutover

Before deploying the cutover, verify that each Cloud Run service template sets `SESSION_BUCKET` to the new bucket for its environment. Deployers and operators manage environment variables on existing services.

The new session buckets are provisioned. Applying the final configuration removes the old bucket and its IAM grants, so follow this order in each environment.

1. After the cutover merges, let staging deploy, followed by eval. In each environment, upload a session from the browser and verify the signed PUT, transcription, and report before starting cleanup there.
2. Complete the authorized session-data cleanup in that environment, including the quota counter reset. Remove the old bucket setting from Cloud Run, then empty and delete the old bucket. Preserve the eval datasets bucket. Apply the final Terraform configuration for that environment and confirm a fresh plan shows no changes.
3. In production, the owner must first release the cutover through the normal production workflow. Run the same smoke checks and complete the authorized cleanup in production before applying the final production Terraform configuration. [Production workflow](../../../.github/workflows/prod-deploy-prod.yml)

## Secrets

A secret holds a value that must not appear in the repository, such as an API key. Google Secret Manager stores it. Each secret has a name and numbered versions. Every id ends with the environment name.

| Secret id | Holds | Read by |
| --- | --- | --- |
| `uid-hmac-key-<env>` | Key that pseudonymizes user ids in logs | api, worker, voice (eval: backend, worker) |
| `gemini-api-key-<env>`, `anthropic-api-key-<env>`, `openai-api-key-<env>` | LLM provider keys | worker only |
| `resend-api-key-<env>` | Resend key for login emails (product only, because only the product sends email) | api and worker, but the `RESEND_API_KEY` setting is only passed to them when `resend_secret_wired` is true. The api can always read the secret; the worker gets read access only when the flag is true |
| `typesafe-api-key-staging`, `typesafe-api-key-prod`, `typesafe-api-key-eval` | Key for the TypeSafe Jev classifier ([model catalog](../../../onolys/infra/models.yaml)) | The matching environment's worker only |
| `eval-allowed-emails-eval` | Comma-separated list of people allowed into eval | eval backend and worker |

The cost report script reads two admin keys, `anthropic-admin-api-key` and `openai-admin-api-key`, in project `onolys`. An operator creates them by hand; Terraform does not manage them and Cloud Run services are not wired to them. Only the [cost report script](../../../scripts/cost_report/cost_report.py) reads them. [Cost report](cost-report.md#credentials)

The Resend secret is created in the product `modules/environment`. The shared secrets (HMAC key and provider keys) come from `modules/runtime-secrets`, which the eval root also calls.

```mermaid
flowchart LR
    Apply["terraform apply"] -->|"creates an empty secret"| Secret["Secret Manager secret"]
    Seed["seed-secrets.py --env"] -->|"adds a version"| Secret
    Secret -->|"latest version, read when an instance starts"| Run["Cloud Run service"]
    Restart["Redeploy or restart"] -->|"new instances read latest"| Run
```
Source: [secret shells](../../../onolys/infra/modules/runtime-secrets/main.tf), [Resend shell](../../../onolys/infra/modules/environment/secrets.tf), [eval secrets](../../../eval/infra/modules/environment/secrets.tf), [seed script](../../../onolys/infra/scripts/seed-secrets.py) and [service definitions](../../../onolys/infra/modules/environment/services.tf).

Steps for a new environment: apply Terraform, run `uv run onolys/infra/scripts/seed-secrets.py --env <env>` with the keys in your shell environment, then deploy. The script writes `GEMINI_API_KEY` and `ANTHROPIC_API_KEY` by default, generates the HMAC key once, and skips values that have not changed. Use `--map ENVVAR=base-secret-id` for other keys and `--allowlist` for the eval allowlist. To rotate, add a version and restart, as described next. Secret values never go to GitHub or to Terraform state. [Seed script](../../../onolys/infra/scripts/seed-secrets.py)

## Clinician detection model

Staging and production use TypeSafe Jev through its native Decisions API when the worker has `TYPESAFE_API_KEY`. The engine sends the opening turns of the two main speakers with speaker labels replaced by A and B. Until the key is wired, the worker uses the session preset's chat model. Staging's forced-failure presets use their configured chat route. The detection task records the model that answered in the session's `clinician_detection.model` field. [Detection route](../../../onolys/infra/clinician_detection.yaml) · [Worker routing](../../../onolys/api/src/onolys_api/pipeline/engine.py)

Apply Terraform for the environment to create the secret shell and grant its worker access. Load that environment's TypeSafe key securely into the shell as `TYPESAFE_API_KEY`. Seed and attach the secret to the existing worker only after the key is available. The staging example uses the `onolys-staging` project. For production use `target=prod` and `project=onolys`.

```bash
target=staging
project=onolys-staging
uv run onolys/infra/scripts/seed-secrets.py --env "$target" --map TYPESAFE_API_KEY=typesafe-api-key &&
gcloud run services update "onolys-worker-$target" --project "$project" --region us-central1 \
  --update-secrets "TYPESAFE_API_KEY=typesafe-api-key-$target:latest"
```

Routine image deployments retain the worker's secret references. [Secret shell and grant](../../../onolys/infra/modules/environment/secrets.tf) · [Worker deployment](../../../.github/workflows/_deploy-cloudrun.yml)

## Rotating Cloud Run secrets

Terraform sets the secret version to `latest` when it creates a Cloud Run service. Product services use their environment's HMAC key, configured provider keys, and the Resend key where enabled. Eval uses its own HMAC key, allowlist and provider keys. Check the secret references on the live Cloud Run revision. Deployment and operator updates control those references on existing services. [Product service definitions](../../../onolys/infra/modules/environment/services.tf) · [Eval service definitions](../../../eval/infra/modules/environment/services.tf)

For services configured with `latest`, add a version to Secret Manager in the affected environment, then redeploy or restart every service that uses the secret. Cloud Run reads secret-backed environment variables when instances start. Verify the affected flow after rollout. If the HMAC value changes, expect new log pseudonyms and eval deletion audit hashes. [Secret seeding tool](../../../onolys/infra/scripts/seed-secrets.py) · [Cloud Run secret configuration](https://cloud.google.com/run/docs/configuring/services/secrets)

## Auth-email activation

Configure the application origin and sender, seed an enabled Resend secret version, and grant the service identities access to generate action links. Identity Platform points action links at the application's `/auth/action` route. Review the environment’s configured values before enabling email. [Secret wiring](../../../onolys/infra/modules/environment/services.tf) · [Identity policy](../../../onolys/infra/scripts/identity-config.py) · [Email actions](web-email-actions.md)

## Login per environment

Each project has its own Identity Platform user list, so a prod account does not exist in staging or eval. `AUTH_PROJECT` names the project whose Firebase ID tokens the API trusts. That answers "who are you". Eval also checks an email allowlist, which answers "may you come in" ([eval access](../../eval/implementation/eval-infrastructure.md#authentication-and-allowlist)).

`identity.tf` turns on email and password sign-in and `onolys/infra/scripts/identity-config.py` sets what Terraform cannot express: password rules (at least 8 characters), email action links to the app's `/auth/action` page, and authorized domains. Terraform runs the script during `apply`, and only when its inputs change: the script file, the domain list, the project or the callback address. Terraform enables email and password only. The product web app has a Google sign-in button ([`firebase.ts`](../../../onolys/web/src/design-system/auth/firebase.ts) calls `signInWithPopup` with `GoogleAuthProvider`), but nothing in Terraform enables the Google provider. Eval has no self sign-up; an operator creates accounts with [`create-test-user.py`](../../../eval/infra/scripts/create-test-user.py). The identity script can also send Firebase's own emails through Resend SMTP when run with `--smtp-secret`; Terraform does not pass that flag. [Product identity](../../../onolys/infra/identity.tf) · [Identity script](../../../onolys/infra/scripts/identity-config.py) · [Eval identity](../../../eval/infra/identity.tf)

## Alerts

[`alerts.tf`](../../../onolys/infra/modules/environment/alerts.tf) defines three alerts per environment:

| Alert | Fires when |
| --- | --- |
| Failed step or run | An api or worker log line has `status="failed"`. |
| Immediate action | A failed log line carries an `error_code` in `immediate_alert_codes` (today `provider_credits_exhausted`: LLM provider out of credits; `clinician_detection_failed`: clinician detection failed). Emails the owner at once; add a code with one line in `alerts.tf`. Sits beside the Failed step or run alert, so both email. |
| API errors | More than 5 api responses with status 500 or above in 5 minutes. |

The variable `alerts_enabled` switches the alerts on (prod true, staging false). Alerts email the channel defined in [`monitoring.tf`](../../../onolys/infra/monitoring.tf), which Terraform creates for prod only. The channel needs a one-time verification click in the mailbox.

## Firebase files

| File | What it does |
| --- | --- |
| [`onolys/firebase/firebase.json`](../../../onolys/firebase/firebase.json) | Firestore rules and indexes, plus emulator ports. Prod and staging share it; CI picks the project with `--project`. |
| [`eval/firebase/firebase.json`](../../../eval/firebase/firebase.json) and [`.firebaserc`](../../../eval/firebase/.firebaserc) | Eval's own copy, because eval has different rules (deny all) and indexes. `.firebaserc` names its project. |
| [`onolys/web/firebase.json`](../../../onolys/web/firebase.json) | Hosting: serve `dist`, rewrite `/v1/**` to the Cloud Run api, fall back to `index.html`, and set the security headers (CSP). |
| [`onolys/web/.firebaserc`](../../../onolys/web/.firebaserc) | A map from short names (aliases and targets) to a project or Hosting site, for example target `app` to site `onolys-app`. |

The staging target `app-staging` is written in CI by [`scripts/ci/release_target.py`](../../../scripts/ci/release_target.py) from the prod entry, with the staging api and voice addresses. Eval's Hosting policy is derived in CI by [`scripts/ci/hosting_release.py`](../../../scripts/ci/hosting_release.py).

The staging PR publisher uses the same Hosting policy and writes a temporary config for `onolys-staging-app`. Its `/v1/**` rewrite points to `onolys-api-staging`. The preview deployer signs in through the staging `github-preview` workload identity provider. Apply the [staging Terraform](../../../onolys/infra/preview_deployer.tf) to provision that provider and service account before the first preview. The publisher derives the provider from `STAGING_WIF_PROVIDER`. Product CI uses `STAGING_ISOLATED_VITE_FIREBASE_*`, `STAGING_GCP_PROJECT` and `STAGING_VITE_CONTACT_EMAIL` for the build. [Staging preview setup](../implementation/release-flow.md#staging-frontend-previews) · [Publisher](../../../.github/workflows/_deploy-preview.yml)

**Rewrite or direct call.** Prod and staging send `/v1/**` through a Hosting rewrite. Eval's browser calls the backend address directly.

| | Hosting rewrite (product) | Direct call (eval) |
| --- | --- | --- |
| Pros | One domain, so no CORS. Users don't see the Cloud Run address (it is still public). | No extra hop and no 60 s limit. |
| Cons | Hosting cuts rewritten requests at 60 s and cannot carry WebSockets ([Hosting with Cloud Run](https://firebase.google.com/docs/hosting/cloud-run)). | Needs CORS and the backend address in the CSP. |

Because of the rewrite limits, the practice-interview WebSocket skips Hosting: the browser connects straight to the voice service over `wss`, as the CSP `connect-src` in [`firebase.json`](../../../onolys/web/firebase.json) shows.

### Google Analytics in the Hosting policy

Production Hosting allows the following Google Analytics sources in its Content Security Policy (CSP). [Product Hosting policy](../../../onolys/web/firebase.json)

| Directive | Google Analytics sources |
| --- | --- |
| `script-src` | `https://www.googletagmanager.com` |
| `connect-src` | `https://www.googletagmanager.com`, `https://*.google-analytics.com`, `https://*.analytics.google.com`, `https://*.google.com`, `https://stats.g.doubleclick.net` |
| `img-src` | `https://www.googletagmanager.com`, `https://*.google-analytics.com`, `https://*.analytics.google.com`, `https://stats.g.doubleclick.net` |

Staging inherits all three sets of sources when the release script substitutes the staging voice origin. Eval inherits the script and image sources and replaces `connect-src` with its own list, which permits its backend, Firebase Auth and signed storage uploads. The web app requires a measurement ID to load the tag. [Staging derivation](../../../scripts/ci/release_target.py) · [Eval derivation](../../../scripts/ci/hosting_release.py) · [Web analytics configuration](configuration.md#web-analytics)
