# Environment infrastructure

`onolys/infra/` is the Terraform root for production (`onolys`) and staging
(`onolys-staging`). Each environment directory contains its backend configuration,
committed `terraform.tfvars`, and runtime routes/STT/voice YAML. Shared resources
live in `modules/environment/`, built on the modules `runtime-core` (Firestore, session bucket, queue,
sweep, service accounts, data IAM), `runtime-secrets` and `deployer-access`, which the eval root also
calls with its own inputs. `models.yaml` is the shared model catalog.
Firebase rules, indexes and emulator configuration live in [firebase/](../firebase/).

Use the Terraform version in [.terraform-version](.terraform-version) and the
committed root dependency lock file. State buckets already exist; bootstrap and
example configurations have been retired. Any existing local bootstrap state is
operator-owned and must remain untouched.

## Commands and state

Run the wrapper from any directory. These examples assume the repository root:

```sh
onolys/infra/tf.sh staging plan
onolys/infra/tf.sh staging output -json web_env
onolys/infra/tf.sh staging state list
onolys/infra/tf.sh prod plan
onolys/infra/tf.sh prod output -raw deployer_email
```

The wrapper uses `onolys/infra/<env>/.terraform` as `TF_DATA_DIR` and runs
`init -reconfigure` with that environment's backend before live commands.
Production retains bucket `onolys-tfstate`, prefix `infra`; staging retains bucket
`onolys-staging-tfstate`, prefix `environment`. These remain separate states;
selecting an environment does not migrate state between them.

Terraform configures new Cloud Run services to use the `latest` version of each
wired secret. To rotate a secret used through `latest`, add a version in Secret
Manager and redeploy or restart its consumers. See the
[secret rotation guide](../../docs/onolys/reference/infra.md#rotating-cloud-run-secrets).

Plan/apply use the selected `terraform.tfvars` and a final selected-environment variable. Terraform never rewrites live Cloud Run env or secret refs (deploys own them; see [Cloud Run ownership](../../docs/onolys/reference/infra.md#cloud-run-ownership)). `resend_secret_wired` stays committed in
`<env>/terraform.tfvars`. Committed values are source defaults, not a record of deployed
revisions. Keep secret values out of tfvars and state. `onolys/infra/scripts/seed-secrets.py`
writes values to existing Secret Manager shells. `onolys/infra/scripts/create-test-user.py`
manages test users, and `onolys/infra/scripts/identity-config.py` manages identity policy.

`plan -out=/tmp/staging.tfplan` remains available for inspection with
`onolys/infra/tf.sh staging show /tmp/staging.tfplan`. Saved-plan apply is unsupported:
Terraform embeds the backend in the plan and uses it instead of the currently
selected backend ([Terraform backend documentation](https://developer.hashicorp.com/terraform/language/backend)).
The wrapper always supplies environment variables to apply, so Terraform rejects
saved-plan arguments. During the session storage cutover, finish that environment's
release, smoke checks, and cleanup before running `onolys/infra/tf.sh staging apply`
or `onolys/infra/tf.sh prod apply`. Review the interactive plan before confirming.
[Session storage cutover](../../docs/onolys/reference/infra.md#session-storage-cutover)

Canonical outputs replace the former production-specific names:

| Current output | Former production output | Consumer |
|---|---|---|
| `deployer_email` | `deployer_prod_email` | `PROD_DEPLOYER_SA` or the staging deployer variable |
| `web_env` | `web_env_prod` | `PROD_VITE_*` / `STAGING_ISOLATED_VITE_*` |
| `voice_url` | `voice_url_prod` | Browser voice URL; convert `https://` to `wss://` |

The prod-deploy-prod resolve step uses the staging-only outputs `release_resolver_wif_provider`
and `release_resolver_email` (GitHub vars `STAGING_RESOLVER_WIF_PROVIDER` and
`STAGING_RESOLVER_SA`).

## Offline checks

```sh
onolys/infra/tf.sh prod fmt -check -recursive
onolys/infra/tf.sh prod validate
onolys/infra/tf.sh prod test
python3 -m pytest onolys/infra/scripts/tests -q
```

Validate/test initialize with `-backend=false`; Terraform tests use mocked providers
and plan assertions. The three Python test files exercise the retained scripts.
Runtime YAML is baked into the image under `/app/config/` (`models.yaml`, `routes-base.yaml`,
`clinician_detection.yaml`, `stt_providers.yaml`, `voice_providers.yaml`) and `/app/config/<env>/routes.yaml`; repository paths
are `onolys/infra/*.yaml` and `onolys/infra/<env>/routes.yaml`.

## State and database migrations

For a change that migrates Terraform state, domains, or databases, complete the
owner-authorized checks and review live plans in staging first. Account for all
planned resource changes before confirming an apply.

When a staging migration includes a protected named database with the `ABANDON`
policy, preserve its protection until deletion is authorized. Check the database
list separately from any Terraform address move and confirm only `(default)`
remains after the migration. After each authorized apply, re-plan and verify the
next staging deployment uses the intended Firebase paths and image configuration.
