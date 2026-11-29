# Environment infrastructure

`infra/` is the Terraform root for production (`onolys`) and staging
(`onolys-staging`). Each environment directory contains its backend configuration,
committed `terraform.tfvars`, and runtime routes/STT/voice YAML. Shared resources
live in `modules/environment/`; `models.yaml` is the shared model catalog.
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

Plan/apply use the selected `terraform.tfvars`, optional ignored
`infra/<env>/live.tfvars`, and a final selected-environment variable. Put verified
live `git_sha`/`llm_*` overrides in that local file before the migration plan;
committed values are source defaults, not a record of deployed revisions. Keep
secret values out of tfvars and state. `scripts/seed-secrets.py` writes values to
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
| `deployer_email` | `deployer_prod_email` | `DEPLOYER_PROD_SA` or the staging deployer variable |
| `web_env` | `web_env_prod` | `PROD_VITE_*` / `STAGING_ISOLATED_VITE_*` |
| `voice_url` | `voice_url_prod` | Browser voice URL; convert `https://` to `wss://` |

`deployer_staging_email` remains a production-only output for the legacy resolver;
it is distinct from staging's own `deployer_email`.

## Offline checks

```sh
infra/tf.sh prod fmt -check -recursive
infra/tf.sh prod validate
infra/tf.sh prod test
python3 -m pytest infra/scripts -q
```

Validate/test initialize with `-backend=false`; Terraform tests use mocked providers
and plan assertions. The three Python test files exercise the retained scripts.
Runtime YAML is baked into the image under `/app/config/<env>/` and
`/app/config/models.yaml`; repository paths are `infra/<env>/` and `infra/models.yaml`.

## Post-merge migration gates

Follow the approved [migration requirements and procedure](../docs/agent_files/refactor-revamp-20261128-0102/09-infra-per-env/PRD.md)
and [address inventory](../docs/agent_files/refactor-revamp-20261128-0102/09-infra-per-env/code-2026-11-29-task4-address-inventory.md).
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
uses the new Firebase paths and image config. Remove temporary moved/removed
blocks and retired-domain inputs only after both migrations and their follow-up
checks succeed. Backend access, migration and deployment have not been performed
by the offline restructuring tasks.
