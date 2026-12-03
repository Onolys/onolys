# Eval infrastructure

**Audience:** infrastructure maintainers.

This root manages the `onolys-eval` project only: eval backend and worker Cloud Run services, Cloud Tasks,
buckets, Firestore database, Hosting site, identity, secrets, IAM and the deployer identity. Product staging and
production are owned by `Onolys/onolys` and are not defined here; the root refuses any project other than `onolys-eval`.
The eval services live in `modules/environment/`. The data plane, secret shells and deployer grants come from
`onolys/infra/modules/{runtime-core,runtime-secrets,deployer-access}` with eval inputs.

See [runtime settings and staged rollout](../../docs/eval/implementation/isolated-environments.md).
No apply, database deletion or deployment is automatic from this source checkout.

CI runs formatting, validation and provider-mocked plan assertions. Use Terraform 1.9.8
and the committed provider lock file. Never use the product's state backend for eval.

## Plan and apply

The [Terraform wrapper](../../onolys/infra/tf.sh) reads the state backend from
[`eval/backend.hcl`](eval/backend.hcl) and environment inputs from
[`eval/terraform.tfvars`](eval/terraform.tfvars). The state bucket is
`onolys-eval-tfstate` with prefix `environment`. The `eval-deploy` workflow
manages the services' image, `GIT_SHA` and live environment variables.

Set `TF_VAR_secret_versions` to an eval-only JSON object keyed by environment
variable name. Supply the reviewed positive version IDs for `UID_HMAC_KEY`,
`ALLOWED_EMAILS` and every configured `llm_secrets` or `stt_secrets` key.
Both eval services use the same HMAC and allowlist versions. The worker also
uses the provider pins.

Apply and verify the numbered references on both eval services before enabling
image releases. The image workflow inherits the Terraform-managed references.
Use the shared [rollout and rollback procedure](../../docs/onolys/reference/infra.md#pinning-and-rotating-cloud-run-secrets)
with eval's own version map and state. After an allowlist change, confirm both
services run the intended version and check that removed accounts are denied.
During rollback, verify that the chosen allowlist still enforces intended access.

Run from the repository root.

```sh
onolys/infra/tf.sh eval plan
onolys/infra/tf.sh eval apply
```

Terraform owns `llm_secrets` and `stt_secrets`, which map environment variable names
to Secret Manager base IDs. Provision secret shells before seeding them and applying
the full service configuration. Seed secret values separately with `onolys/infra/scripts/seed-secrets.py --env eval`.
