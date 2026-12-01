# Environment infrastructure

`infra/` is the Terraform root for production (`onolys`) and staging
(`onolys-staging`). Each environment directory contains its backend configuration,
committed `terraform.tfvars`, and runtime routes/STT/voice YAML. Shared resources
live in `modules/environment/`, built on the modules `runtime-core` (Firestore, audio bucket, queue,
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
infra/tf.sh staging plan
infra/tf.sh staging output -json web_env
infra/tf.sh staging state list
infra/tf.sh prod plan
infra/tf.sh prod output -raw deployer_email
```

The wrapper uses `infra/<env>/.terraform` as `TF_DATA_DIR` and runs
`init -reconfigure` with that environment's backend before live commands.
Production retains bucket `onolys-tfstate`, prefix `infra`; staging retains bucket
`onolys-staging-tfstate`, prefix `environment`. These remain separate states;
selecting an environment does not migrate state between them.

For plan and apply, supply the selected environment's reviewed JSON version map in
`TF_VAR_secret_versions`. It contains the HMAC version, each wired provider key's version
and the Resend version when mail is enabled. See the
[secret rollout and rollback procedure](../../docs/reference/infra.md#pinning-and-rotating-cloud-run-secrets).

Plan/apply use the selected `terraform.tfvars`, the ignored `infra/<env>/live.tfvars`, and a
final selected-environment variable. Before `plan|apply|refresh`, `tf.sh` runs
`scripts/live-tfvars.py <env>`, which reads the live api service through the Cloud Run API
(ADC, no `gcloud`) and rewrites `live.tfvars` with `git_sha` and `llm_provider|model|effort`
(deploys own those values; no manual copying). `resend_secret_wired` stays committed in
`<env>/terraform.tfvars`. Committed values are source defaults, not a record of deployed
revisions. Keep secret values out of tfvars and state. `scripts/seed-secrets.py` writes values to
existing Secret Manager shells; `create-test-user.py` and `identity-config.py`
manage test users and identity policy respectively.

`plan -out=/tmp/staging.tfplan` remains available for inspection with
`infra/tf.sh staging show /tmp/staging.tfplan`. Saved-plan apply is unsupported:
Terraform embeds the backend in the plan and uses it instead of the currently
selected backend ([Terraform backend documentation](https://developer.hashicorp.com/terraform/language/backend)).
The wrapper always supplies environment variables to apply, so Terraform rejects
saved-plan arguments. After the migration gates below, use plain interactive
`infra/tf.sh staging apply`, then `infra/tf.sh prod apply` and review each proposed
plan before confirming.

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
infra/tf.sh prod fmt -check -recursive
infra/tf.sh prod validate
infra/tf.sh prod test
python3 -m pytest infra/scripts -q
```

Validate/test initialize with `-backend=false`; Terraform tests use mocked providers
and plan assertions. The three Python test files exercise the retained scripts.
Runtime YAML is baked into the image under `/app/config/` (`models.yaml`, `routes-base.yaml`,
`stt_providers.yaml`, `voice_providers.yaml`) and `/app/config/<env>/routes.yaml`; repository paths
are `infra/*.yaml` and `infra/<env>/routes.yaml`.

## Post-merge migration gates

Migration is an owner-run, post-merge procedure.
The unified root has only been checked offline. Before applying, complete the
separate authorized state/domain checks and inspect live plans, staging first,
then production. Expected changes include address moves, identity provisioner
updates, retired email-rate TTL removal, and the staging database/IAM/session TTL
and Cloud Run database-setting transitions. Stop on any unaccounted resource
change.

Staging's named database is protected and uses `ABANDON`; replacing its Terraform
address does not prove the old database was deleted. Complete the explicit
protection/deletion gate and confirm only `(default)` remains. Preserve the
existing protections until that gate is authorized. After each authorized
interactive apply, re-plan to prove no changes; verify the next staging deployment
uses the new Firebase paths and image config. Backend access, migration and
deployment were not performed by the offline restructuring tasks.
