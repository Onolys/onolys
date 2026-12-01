# Release identity and eval index readiness

| Scope | Implementation | Change |
| --- | --- | --- |
| [F-058](../chore-audit-20261201-0350/report.md#finding-f-058) | Staging and prod bind the deployer to the top-level release workflow's mapped file in its own project's pool. The provider validates repository, workflow ref and event. Prod also checks the `production` environment. | `9d441e19` |
| [Eval privacy PR #106](https://github.com/Onolys/onolys/pull/106) release dependency | The Firestore job polls the selected project's database after Firebase deploy. Every composite declared by the checked-out config, including all four eval history indexes, must match an index in `READY` state before the worker, backend and Hosting proceed. | `8e1c3e72` |

## Release trust review

- Staging accepts `prod-deploy-staging.yml` on main for automatic `workflow_run` and manual `workflow_dispatch`. The existing release scope and current-main CI checks run before cloud auth.
- Prod accepts `prod-deploy-prod.yml` with `production` on manual dispatch from main or a push of a `v*` tag. The tag pattern excludes slashes, matching GitHub Actions trigger semantics. [GitHub's branch and tag filters](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#patterns-to-match-branches-and-tags)
- Direct jobs and jobs in the shared Cloud Run workflow present the top-level `workflow_ref`. The prod resolver runs before approval using its own read-only staging identity and pool. [GitHub's OIDC claims](https://docs.github.com/en/actions/reference/security/oidc#custom-claims-provided-by-github)
- The eval gate uses the existing Firestore index-admin grant and the read-only composite list with an explicit project and database. It compares collection, query/API scope and ordered fields, including Firestore's implicit document-name direction. Absent/building indexes, list errors, and a five-minute readiness deadline keep the dependent rollout from proceeding. [Firestore Admin index schema](https://docs.cloud.google.com/firestore/docs/reference/rest/Shared.Types#Index) · [gcloud list reference](https://docs.cloud.google.com/sdk/gcloud/reference/firestore/indexes/composite/list)

## Verification

- Local static checks passed for Terraform 1.9.8 format and backend-disabled validation, actionlint, Ruff, Python compilation, import boundaries, PR LLM/STT key references, eval source config, and the Git diff.
- Product CI has mocked Terraform assertions for both provider conditions and both service-account bindings. Eval CI has synthetic responses for missing and building indexes, wrong project, database, scope and field order, errors, and the readiness timeout.
- GitHub reported staging and eval release workflows as manually disabled. This branch requires no live service access to verify in CI.

## Deferred operator checks

Review and apply the staging and prod Terraform changes before relying on the new federation boundary. Verify the first approved release for each intended authentication path and confirm the eval Firestore readiness job before the worker and backend receive traffic.
