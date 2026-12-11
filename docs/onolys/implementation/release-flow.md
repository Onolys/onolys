# Release flow

**Audience:** contributors and operators checking how a commit reaches staging, production or eval.

```mermaid
flowchart LR
    Pr["Pull request CI"] -->|"merge"| Main["Push to main · prod-ci"]
    Main -->|"successful push CI"| Scope["Staging scope · build image"]
    Scope -->|"in scope"| Staging["Staging API · worker · voice · rules · web"]
    Staging --> StagingSmoke["Staging smoke"]
    Staging -.->|"staging image digest"| Resolve["Manual prod dispatch · resolve · build web"]
    Resolve --> Review["Production review"]
    Review --> Deploy["Production deploy · smoke"]
    Deploy --> Tag["Tag the release"]
    Eval["Eval CI on main → eval-deploy"]
```
Source: [`.github/workflows/prod-ci.yml`](../../../.github/workflows/prod-ci.yml), [`.github/workflows/prod-deploy-staging.yml`](../../../.github/workflows/prod-deploy-staging.yml), [`.github/workflows/prod-deploy-prod.yml`](../../../.github/workflows/prod-deploy-prod.yml) and [`.github/workflows/eval-deploy.yml`](../../../.github/workflows/eval-deploy.yml).

## Pull request checks

Product and eval CI run on pull requests and pushes to `main`. Their `changes` jobs use the shared path filters to select checks from the PR diff. Product checks cover the engine, API unit and emulator tests, Firestore rules, web and end-to-end tests, image checks and infrastructure. On `main`, a change in an area's paths since its last successful push CI selects all that workflow's checks. A missing or unreadable comparison also selects them all. The `prod-required` and `eval-required` jobs run even when scoped jobs skip. Shared repository checks, including the docs link check, feed `repo-required`. [Product CI](../../../.github/workflows/prod-ci.yml) · [Eval CI](../../../.github/workflows/eval-ci.yml) · [Repository checks](../../../.github/workflows/repo-checks.yml) · [Path filters](../../../.github/path-filters.yml)

### Staging frontend previews

After successful product CI, a same-repository PR to `main` that changes the built product frontend gets an **Open the staging frontend preview** link in a bot comment and the publisher's run summary. Firebase Hosting refreshes the `pr-<number>` channel for three days on each deploy. The publisher uses its own staging Hosting identity and verifies that the artifact came from the latest successful attempt for the current PR head. [Product CI](../../../.github/workflows/prod-ci.yml) · [Staging preview publisher](../../../.github/workflows/prod-preview-staging.yml)

The preview serves the PR's frontend and uses the existing staging Firebase project and API. Sign in with a staging email/password test account and use test data. Use the live staging URL for Google sign-in, direct recording uploads and live voice, which depend on their configured allowed origins. [Staging Hosting configuration](../reference/infra.md#firebase-files)

The first preview requires the workflow on `main` and an infrastructure maintainer to activate its Hosting identity. From the repository root, plan these resources and verify that the changes apply to the preview identity before running the apply command. Then open or update an eligible frontend PR. [Terraform instructions](../reference/infra.md#terraform-state-roots-and-modules) · [Preview identity](../../../onolys/infra/preview_deployer.tf)

```bash
preview_targets=(
  -target=google_iam_workload_identity_pool_provider.github_preview
  -target=google_service_account.preview_deployer
  -target=google_service_account_iam_member.preview_deployer_wif
  -target=google_project_iam_member.preview_deployer
)
onolys/infra/tf.sh staging plan "${preview_targets[@]}"
# Review the plan before applying.
onolys/infra/tf.sh staging apply "${preview_targets[@]}"
```

## Staging

1. `prod-deploy-staging` runs after `prod-ci` completes on `main`. Its `scope` job rejects failed CI and anything other than push CI for this repository's own `main`. It selects a deploy when the product area changed since the last successful automatic staging run or when no comparison base is available. A manual dispatch defaults to `dry_run=true` and reports scope only. Its optional `base` overrides the comparison commit. [Scope workflow](../../../.github/workflows/_deploy-scope.yml) · [Scope decision](../../../.github/actions/deploy-scope/action.yml)
2. `build` runs when scope selects a deploy and dry run is off. It verifies that the target is the current `main` commit with successful push CI for that exact SHA, including on manual runs. It pushes one product image to Artifact Registry and shares its digest with the Cloud Run jobs. [Staging workflow](../../../.github/workflows/prod-deploy-staging.yml) · [Release target check](../../../scripts/ci/verify_release.cjs)
3. `deploy-api` and Firestore `rules` wait for `build`. After the API deploy, `deploy-worker` and `deploy-voice` use the same image digest, and `web` builds and publishes the frontend to Firebase Hosting. `smoke` waits for all of them and checks that the Hosting rewrite to `/v1/healthz` reports the deployed SHA. [Staging workflow](../../../.github/workflows/prod-deploy-staging.yml)

## Production

1. Run `prod-deploy-prod` with `workflow_dispatch` from `main`. Supply a full commit `sha`, a `version` tag in the form `prod-YYYY-MM-DD.N`, or leave both blank to use the commit currently on the staging API. Product releases use this dispatch. Pushing a `v*` tag starts no release workflow. [Production workflow](../../../.github/workflows/prod-deploy-prod.yml) · [Production deployer policy](../../../onolys/infra/deployer.tf)
2. `resolve` reads the staging registry with a read-only identity. It requires a Cloud Run revision on each staging service (API, worker and voice) with the selected commit in `GIT_SHA` and a matching image digest. A revision can match the registry digest or a platform digest listed in its image index. Production uses the registry digest. `build-web` follows `resolve` and produces the frontend artifact for the selected commit before the production review. [Production workflow](../../../.github/workflows/prod-deploy-prod.yml) · [Revision matching](../../../scripts/ci/staging_ran_image.py)
3. `deploy-api`, `deploy-worker`, `deploy-voice`, Firestore `rules` and Hosting `web` wait for the web build and the shared GitHub `production` environment approval. `smoke` then verifies the production API's reported commit through Hosting. After all deployment jobs and smoke succeed, `tag` creates a new annotated `prod-YYYY-MM-DD.N` tag, including for rollbacks and redeploys. If GitHub rejects the tag push because of workflow permissions, the job summary records the deployed commit and commands for pushing the tag manually. [Production workflow](../../../.github/workflows/prod-deploy-prod.yml) · [Cloud Run deploy](../../../.github/workflows/_deploy-cloudrun.yml) · [Hosting deploy](../../../.github/workflows/_deploy-hosting.yml) · [Missing production tag](../reference/infra.md#if-the-prod-tag-is-missing)

## What a deploy covers

A deploy ships code and settings only. No workflow runs Terraform. Terraform changes are applied by hand, as described in [Who changes what](../reference/infra.md#who-changes-what).

| | Staging (automatic) | Production (manual) |
| --- | --- | --- |
| Starts | After push CI passes on `main`, or **Run workflow** in GitHub Actions | **Run workflow** in GitHub Actions only |
| Gate | The scope check asks "did anything in the product area change since the last green staging deploy?" | None. Production always deploys everything. |
| What redeploys | All or nothing. If anything in the area changed, api, worker, voice, Firestore rules and Hosting all redeploy. If not, all of them skip. | api, worker, voice, Firestore rules and Hosting, every time |
| Approval | None (`staging` GitHub environment) | A required reviewer approves in the `production` GitHub environment |

Redeploying rules or Hosting that did not change is harmless: the content is the same and the deploy only publishes a new version of it. [Scope workflow](../../../.github/workflows/_deploy-scope.yml) · [Staging workflow](../../../.github/workflows/prod-deploy-staging.yml) · [Production workflow](../../../.github/workflows/prod-deploy-prod.yml)

## Eval

`eval-deploy` follows successful push-triggered `eval-ci` on this repository's `main`, with the same scope logic applied to the eval area. Manual dispatch supports the same dry-run and comparison-base inputs. For a selected deploy, `build` verifies that the exact commit is still current `main` and passed eval push CI. `firestore` then publishes rules and waits for indexes. Next, `deploy-worker` and `deploy-backend` run in order. `build-site` builds the frontend after the backend deploy, and `site` publishes it to Hosting. `smoke` uses HTTP requests to verify that an anonymous call to the backend's `/v1/me` returns `401` and the Hosting `Content-Security-Policy` header contains the backend origin. [Eval deployment workflow](../../../.github/workflows/eval-deploy.yml) · [Eval infrastructure](../../eval/implementation/eval-infrastructure.md)
