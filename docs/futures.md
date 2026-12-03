# Future work

**Audience:** maintainers and coding agents.

## Narrow deployment permissions under one production review

The deployment target uses one GitHub Actions environment per release destination (`production`, `staging`, and `eval`). Each destination uses its existing Google Cloud project and deployer identity. Production has one protected review. Staging and eval deploy automatically without reviewer approval.

Audit finding F-059 identified that the Hosting build ran in a deploy job that could mint cloud credentials. PR #115 moved the build to an unprivileged job and made the publisher verify the build artifact before publishing. Its dedicated Hosting publisher identity within the project required a second protected GitHub environment for production. [PR #115](https://github.com/Onolys/onolys/pull/115)

Tighten Google Cloud authorization so trusted deployment jobs receive only the permissions they need, with separate permissions for Cloud Run and Firestore deployment versus Firebase Hosting publication. Bind each permission set to the expected GitHub Actions job workflow and approved Git ref while keeping one shared production review. Keep the build unprivileged and preserve verification of the artifact's producer, immutable ID, and SHA-256 digest before publication.

## Feature flags

Feature flags are deferred. They could support gradual rollouts and let maintainers disable a feature without redeploying.
