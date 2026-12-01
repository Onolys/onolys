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
`environment-eval.tfvars` using the files under `examples/`. The `eval-deploy` workflow owns the
services' image, `GIT_SHA` and live env; Terraform ignores them, so plans do not need live values.

Set `TF_VAR_secret_versions` to an eval-only JSON object keyed by environment
variable name. Supply the reviewed positive version IDs for `UID_HMAC_KEY`,
`ALLOWED_EMAILS` and every configured `llm_secrets` or `stt_secrets` key.
Both eval services use the same HMAC and allowlist versions. The worker also
uses the provider pins.

Apply and verify the numbered references on both eval services before enabling
image releases. The image workflow inherits the Terraform-managed references.
Use the shared [rollout and rollback procedure](../../../docs/onolys/reference/infra.md#pinning-and-rotating-cloud-run-secrets)
with eval's own version map and state. After an allowlist change, confirm both
services run the intended version and check that removed accounts are denied.
During rollback, verify that the chosen allowlist still enforces intended access.

Run from the repository root.

```sh
terraform -chdir=eval/infra/isolated-environment init -backend-config=backend-eval.hcl
terraform -chdir=eval/infra/isolated-environment plan \
  -var-file=environment-eval.tfvars
terraform -chdir=eval/infra/isolated-environment apply \
  -var-file=environment-eval.tfvars
```

Terraform owns `llm_secrets` and `stt_secrets`, which map environment variable names
to Secret Manager base IDs. Provision secret shells before seeding them and applying
the full service configuration. Seed secret values separately with `onolys/infra/scripts/seed-secrets.py --env eval`.
