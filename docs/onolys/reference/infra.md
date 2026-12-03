# Product infrastructure

**Audience:** maintainers and cloud operators.

Staging uses the `onolys-staging` project. Production uses `onolys`. Each environment selects its own Terraform backend and variables. Firebase Hosting routes `/v1` to the API service. Firestore stores session and status records, Cloud Storage holds recordings and artifacts, and Cloud Tasks delivers background work. The browser can read its own session status document under the product Firestore rules. [Terraform root](../../../onolys/infra/README.md) · [Hosting routes](../../../onolys/web/firebase.json) · [Firestore rules](../../../onolys/firebase/firestore.rules)

## Cloud Run ownership

The product has separate Cloud Run API, worker and voice services. Terraform creates the services and manages infrastructure such as IAM and storage. After creation, the service template lifecycle leaves images, environment variables and secret references under deployment or operator control. Use the environment wrapper to select the correct state and inputs for a Terraform operation. [Service definitions](../../../onolys/infra/modules/environment/services.tf) · [Voice service](../../../onolys/infra/modules/environment/voice.tf) · [Terraform wrapper](../../../onolys/infra/tf.sh)

The staging workflow admits the current main commit with successful CI for that exact commit before building and deploying the selected scope. Staging uses the `staging` GitHub environment and deploys without reviewer approval. The production workflow promotes an image digest that ran in staging and runs on manual dispatch from `main`. Cloud Run, Firestore and Hosting release jobs share the `production` GitHub environment and one required review. The production web build runs without cloud deployment credentials, and the Hosting publisher verifies its artifact before publication. Each destination's deploy jobs use its own project's deployer identity. [Staging workflow](../../../.github/workflows/prod-deploy-staging.yml) · [Production workflow](../../../.github/workflows/prod-deploy-prod.yml) · [Deployer configuration](../../../onolys/infra/deployer.tf)

## LLM provider and model

Staging uses the `LLM_PROVIDER`, `LLM_MODEL` and `LLM_EFFORT` repository variables. Production uses `PROD_LLM_PROVIDER`, `PROD_LLM_MODEL` and `PROD_LLM_EFFORT`. Set the provider and model together. Use a tier ID from the model catalog for the model value. You can set effort on its own when every effective text route supports it. Blank values clear overrides on the next deploy. Both workflows pass the validated settings to the API and worker. The route loader applies presets last. [Staging routes](../../../onolys/infra/staging/routes.yaml) · [Production routes](../../../onolys/infra/prod/routes.yaml) · [Model catalog](../../../onolys/infra/models.yaml) · [Route precedence](../implementation/llm-client.md)

Staging validates the variables before cloud authentication. Production validates nonblank settings against the promoted image before deploying. A production rollback uses the current production variables. Clear them before dispatch if you want the selected image's route defaults. [Staging workflow](../../../.github/workflows/prod-deploy-staging.yml) · [Production workflow](../../../.github/workflows/prod-deploy-prod.yml) · [Validator](../../../scripts/ci/validate_staging_llm.py)

## If the prod tag is missing

The tag job runs after the production deployment and smoke check. It warns if GitHub refuses the tag push because of workflow permissions. The production deployment is already live. Check `/v1/healthz` for `code_version`, which identifies the API commit in service. Use the production run summary for the deployed commit, suggested tag, image digest, run URL and manual tagging commands. Check `git ls-remote --tags --refs origin 'prod-*'` for the next free tag number and follow those commands with an identity that has permission to push the tag. To select a release in a rollback while its tag is missing, dispatch the production workflow with that release's full commit SHA. [Production workflow](../../../.github/workflows/prod-deploy-prod.yml)

## Session storage cutover

Before deploying the cutover, verify that each Cloud Run service template sets `SESSION_BUCKET` to the new bucket for its environment. Deployers and operators manage environment variables on existing services.

The new session buckets are provisioned. Applying the final configuration removes the old bucket and its IAM grants, so follow this order in each environment.

1. After the cutover merges, let staging deploy, followed by eval. In each environment, upload a session from the browser and verify the signed PUT, transcription, and report before starting cleanup there.
2. Complete the authorized session-data cleanup in that environment, including the quota counter reset. Remove the old bucket setting from Cloud Run, then empty and delete the old bucket. Preserve the eval datasets bucket. Apply the final Terraform configuration for that environment and confirm a fresh plan shows no changes.
3. In production, the owner must first release the cutover through the normal production workflow. Run the same smoke checks and complete the authorized cleanup in production before applying the final production Terraform configuration. [Production workflow](../../../.github/workflows/prod-deploy-prod.yml)

## Rotating Cloud Run secrets

Terraform sets the secret version to `latest` when it creates a Cloud Run service. Product services use their environment's HMAC key, configured provider keys, and the Resend key where enabled. Eval uses its own HMAC key, allowlist and provider keys. Check the secret references on the live Cloud Run revision. Deployment and operator updates control those references on existing services. [Product service definitions](../../../onolys/infra/modules/environment/services.tf) · [Eval service definitions](../../../eval/infra/modules/environment/services.tf)

For services configured with `latest`, add a version to Secret Manager in the affected environment, then redeploy or restart every service that uses the secret. Cloud Run reads secret-backed environment variables when instances start. Verify the affected flow after rollout. If the HMAC value changes, expect new log pseudonyms and eval deletion audit hashes. [Secret seeding tool](../../../onolys/infra/scripts/seed-secrets.py) · [Cloud Run secret configuration](https://cloud.google.com/run/docs/configuring/services/secrets)

## Auth-email activation

Configure the application origin and sender, seed an enabled Resend secret version, and grant the service identities access to generate action links. Identity Platform points action links at the application's `/auth/action` route. Review the environment’s configured values before enabling email. [Secret wiring](../../../onolys/infra/modules/environment/services.tf) · [Identity policy](../../../onolys/infra/scripts/identity-config.py) · [Email actions](web-email-actions.md)
