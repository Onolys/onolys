# Cutover runbook

[PR 1 (#103)](https://github.com/Onolys/onolys/pull/103) merged as `a92886b2`. Prior cutover work is recorded in the [cutover evidence](cutover-evidence.md). The owner will perform the remaining operational follow-ups when ready. These follow-ups do not gate implementation or its PRs.

## Completed cutover work

1. Live data ([#154](https://github.com/Onolys/onolys/pull/154)). Firestore run collections were empty. Both current run composites were READY. Nine datasets were reconverted and uploaded, with zero manifest or Gold readback mismatches. Two retired datasets and old audio artifacts were removed. [D08](https://github.com/Onolys/onolys/pull/130) removed the run and manifest `endpoint` field and endpoint index, so the original backfill and endpoint-index instructions are obsolete.
2. Eval WIF ([#160](https://github.com/Onolys/onolys/pull/160)). The new repository/workflow identity was applied and verified. The eval environment has a main-only deployment policy and `GCP_REGION` is set to `us-central1`. The apply left failed latest-created eval revisions while the previous Ready revisions continued serving.
3. Staging resolver WIF ([#164](https://github.com/Onolys/onolys/pull/164)). The targeted apply and verification were completed after [#161](https://github.com/Onolys/onolys/pull/161) fixed ownership of Cloud Run environment variables and secret refs. Eval Terraform reported no changes. The next successful eval deployment must still replace the failed revisions.

## Deferred owner follow-ups

1. Run staging and eval workflow scope dry runs. Confirm an eval-only diff skips staging, and a docs-only diff skips both workflows. Use the existing `workflow_dispatch` dry-run option with representative base and head SHAs.
2. Before the first authorized eval deployment, compare the target commit's dataset conversion contract with the previously verified uploads and publish any updated manifests or Gold required by that commit. Confirm any required Hosting publisher identities and protected environments pass the workflow preflight. Run the authorized staging and eval deploys from merged `main`. Verify green deploy jobs and Ready Cloud Run revisions serving the deployment commit's `GIT_SHA`. Check the eval backend returns HTTP 200 for `GET /v1/datasets` and that `GET /v1/runs` loads without errors.
3. Verify on main that a docs-only change yields `deploy=false` in both scope jobs without creating a Cloud Run revision. Complete the [CI/deploy acceptance walk](TASKS.md#task-12--final-acceptance-walk) and [config verification](../03-config-endpoint/TASKS.md#task-6--final-verification).
4. Review full staging and prod Terraform drift separately. The last recorded read-only plans after the ownership fix showed staging 8 add, 4 change, 17 destroy and prod 11 add, 2 change, 4 destroy. Review a fresh plan and confirm the correct project and secret versions before deciding what to apply. The prior targeted staging apply does not cover the full drift.
5. Archive `Onolys/onolys-eval` and `onolys-common` and delete old repo variables only after the first green merged `eval-deploy`. Review or enable the `main` protection ruleset and required checks (`prod-required`, `eval-required`, `repo-required`) as a separate repository-admin follow-up.
