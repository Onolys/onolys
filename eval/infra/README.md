# Eval infrastructure

**Audience:** infrastructure maintainers.

This root manages the `onolys-eval` project only: eval backend and worker Cloud Run services, Cloud Tasks,
buckets, Firestore database, Hosting site, identity, secrets, IAM and the deployer identity. Product staging and
production are owned by `Onolys/onolys` and are not defined here; the root refuses any project other than `onolys-eval`.
The eval services live in `modules/environment/`. The data plane, secret shells and deployer grants come from
`onolys/infra/modules/{runtime-core,runtime-secrets,deployer-access}` with eval inputs.

See [runtime settings and staged rollout](../../docs/eval/implementation/eval-infrastructure.md).
No apply, database deletion or deployment is automatic from this source checkout.

CI runs formatting, validation and provider-mocked plan assertions. Use Terraform 1.9.8
and the committed provider lock file. Never use the product's state backend for eval.

## Plan and apply

The [Terraform wrapper](../../onolys/infra/tf.sh) reads the state backend from
[`eval/infra/eval/backend.hcl`](./eval/backend.hcl) and environment inputs from
[`eval/infra/eval/terraform.tfvars`](./eval/terraform.tfvars). The state bucket is
`onolys-eval-tfstate` with prefix `environment`. The `eval-deploy` workflow
manages the services' image, `GIT_SHA` and live environment variables.

Terraform configures new eval services to use `latest` for the HMAC key and
email allowlist. The worker also uses `latest` for its provider credentials.
Update the corresponding secret in the eval project's Secret Manager and
redeploy or restart the services that use `latest`. After an allowlist change,
check that removed accounts are denied. [Secret rotation guide](../../docs/onolys/reference/infra.md#rotating-cloud-run-secrets)

Run from the repository root.

```sh
onolys/infra/tf.sh eval plan
```

During the session storage cutover, apply the final configuration after the eval
deployment, smoke checks, and authorized cleanup. [Session storage cutover](../../docs/onolys/reference/infra.md#session-storage-cutover)

```sh
onolys/infra/tf.sh eval apply
```

Terraform owns `llm_secrets` and `stt_secrets`, which map environment variable names
to Secret Manager base IDs. Provision secret shells before seeding them and applying
the full service configuration. Seed secret values separately with `onolys/infra/scripts/seed-secrets.py --env eval`.
