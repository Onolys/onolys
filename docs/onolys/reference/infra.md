# Product infrastructure

**Audience:** maintainers and cloud operators.

Staging uses the `onolys-staging` project. Production uses `onolys`. Each environment selects its own Terraform backend and variables. Firebase Hosting routes `/v1` to the API service. Firestore stores session and status records, Cloud Storage holds recordings and artifacts, and Cloud Tasks delivers background work. The browser can read its own session status document under the product Firestore rules. [Terraform root](../../../onolys/infra/README.md) · [Hosting routes](../../../onolys/web/firebase.json) · [Firestore rules](../../../onolys/firebase/firestore.rules)

## Cloud Run ownership

The product has separate Cloud Run API, worker and voice services. Terraform creates the services and manages infrastructure such as IAM and storage. After creation, the service template lifecycle leaves images, environment variables and secret references under deployment or operator control. Use the environment wrapper to select the correct state and inputs for a Terraform operation. [Service definitions](../../../onolys/infra/modules/environment/services.tf) · [Voice service](../../../onolys/infra/modules/environment/voice.tf) · [Terraform wrapper](../../../onolys/infra/tf.sh)

The staging workflow admits the current main commit with successful CI for that exact commit before building and deploying the selected scope. Staging uses the `staging` GitHub environment and deploys without reviewer approval. The production workflow promotes an image digest that ran in staging and supports manual dispatch and version-tag triggers. Cloud Run, Firestore and Hosting release jobs share the `production` GitHub environment and one required review. The production web build runs without cloud deployment credentials, and the Hosting publisher verifies its artifact before publication. Each destination's deploy jobs use its own project's deployer identity. [Staging workflow](../../../.github/workflows/prod-deploy-staging.yml) · [Production workflow](../../../.github/workflows/prod-deploy-prod.yml) · [Deployer configuration](../../../onolys/infra/deployer.tf)

## Pinning and rotating Cloud Run secrets

For each project, supply a reviewed `TF_VAR_secret_versions` JSON map from Cloud Run environment variable names to positive Secret Manager version numbers. The product map covers `UID_HMAC_KEY`, configured provider secrets, and `RESEND_API_KEY` when wired. Eval has its own version map and consumers. Secret payloads are managed separately from Terraform version inputs. [Product secret inputs](../../../onolys/infra/modules/environment/secrets.tf) · [Eval secret inputs](../../../eval/infra/isolated-environment/README.md#plan-and-apply)

1. Select enabled versions in that environment and retain access to the previous versions during the change. If changing the HMAC value, expect new log pseudonyms and eval deletion audit hashes.
2. Pause image releases while the operator updates the live secret references for every consumer. Cloud Run rolls services separately, so drain in-flight work if shared credentials must switch without overlap.
3. Check the numbered references on ready revisions and on all revisions receiving traffic. Direct traffic to the intended revisions and verify the affected flow before resuming image releases.
4. If the change fails, restore the previous references on every consumer and verify traffic and behavior again. An image rollback and a secret rollback are separate actions. Retire superseded versions after the rollback window.

Cloud Run rollouts inherit the service’s secret configuration. The Terraform map describes environment inputs for a new service. [Product infrastructure guide](../../../onolys/infra/README.md) · [Secret seeding tool](../../../onolys/infra/scripts/seed-secrets.py)

## Auth-email activation

Configure the application origin and sender, wire a numbered Resend secret, and grant the service identities access to generate action links. Identity Platform points action links at the application's `/auth/action` route. Review the environment’s configured values before enabling email. [Secret wiring](../../../onolys/infra/modules/environment/services.tf) · [Identity policy](../../../onolys/infra/scripts/identity-config.py) · [Email actions](web-email-actions.md)
