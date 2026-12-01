# Eval infrastructure

This root manages the `onolys-eval` project only: eval backend and worker Cloud Run services, Cloud Tasks,
buckets, Firestore database, Hosting site, identity, secrets, IAM and the deployer identity. Product staging and
production are owned by `Onolys/onolys` and are not defined here; the root refuses any project other than `onolys-eval`.
The eval services live in `../modules/environment`; its data plane, secret shells and deployer grants come from
`onolys/infra/modules/{runtime-core,runtime-secrets,deployer-access}` with eval inputs.
Examples are in `examples/`; state buckets and credentials are configured separately.

See [runtime settings and staged rollout](../../../docs/eval/implementation/isolated-environments.md).
No apply, database deletion or deployment is automatic from this source checkout.

CI runs formatting, validation and provider-mocked plan assertions. Use Terraform 1.9.8
and the committed provider lock file. Never use the product's state backend for eval.

## Plan and apply

Initialize the eval state backend with `backend-eval.hcl` and set up
`environment-eval.tfvars` using the files under `examples/`. Remove any `git_sha`
assignment from your operator tfvars. The `eval-deploy` workflow owns `GIT_SHA`
on both services. Before each plan or apply, `live-tfvars.py` reads it from
`onolys-eval-backend-eval` and writes the ignored `live.tfvars` file. The script
uses Application Default Credentials with Cloud Run read access and requires
`google-auth` and `requests`.

Set `TF_VAR_secret_versions` to an eval-only JSON object keyed by environment
variable name. Supply the reviewed positive version IDs for `UID_HMAC_KEY`,
`ALLOWED_EMAILS` and every configured `llm_secrets` or `stt_secrets` key.
Both eval services use the same HMAC and allowlist versions. The worker also
uses the provider pins.

Apply and verify the numbered references on both eval services before enabling
image releases. The image workflow inherits the Terraform-managed references.
Use the shared [rollout and rollback procedure](../../../docs/reference/infra.md#pinning-and-rotating-cloud-run-secrets)
with eval's own version map and state. After an allowlist change, confirm both
services run the intended version and check that removed accounts are denied.
During rollback, verify that the chosen allowlist still enforces intended access.

Run from the repository root.

```sh
terraform -chdir=eval/infra/isolated-environment init -backend-config=backend-eval.hcl
python3 onolys/infra/scripts/live-tfvars.py eval && terraform -chdir=eval/infra/isolated-environment plan \
  -var-file=environment-eval.tfvars -var-file=live.tfvars
python3 onolys/infra/scripts/live-tfvars.py eval && terraform -chdir=eval/infra/isolated-environment apply \
  -var-file=environment-eval.tfvars -var-file=live.tfvars
```

If the Terraform `region` differs from `us-central1`, pass that region to the
script with `--region`. For initial provisioning before the backend service
exists, omit the script and `-var-file=live.tfvars` to use the Terraform default.

Terraform owns `llm_secrets` and `stt_secrets`, which map environment variable names
to Secret Manager base IDs. Provision secret shells before seeding them and applying
the full service configuration. Seed secret values separately with `onolys/infra/scripts/seed-secrets.py --env eval`.
