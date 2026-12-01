# Eval record privacy

| Finding | Implementation | Verification |
| --- | --- | --- |
| [F-001](../chore-audit-20261201-0350/report.md#finding-f-001) | Authorize uploads and runs by Firebase UID. Limit reference sharing to an explicit dataset launch opt-in. Gate uploads, history, duplicates, Compare, outputs and mutations on record access. | Synthetic two-account and ownerless-record cases, scoped pagination, compare authorization before data access, and read-only web actions. |
| [F-062](../chore-audit-20261201-0350/report.md#finding-f-062) | Apply the shared private response cache policy to eval and reset client state when the active UID changes. Bind API requests and auth callbacks to the initiating UID. Show sign-in recovery after a second 401 and ignore navigation from an unmounted account. | Synthetic response-header, unexpected-500, account-switch, delayed-401 and delayed-launch cases. |

The Firestore history queries use the owner and shared-reference indexes in `eval/firestore.indexes.json`. Before deploying this backend, the release operator must apply those indexes and verify their Firestore build status is ready. The disabled eval deployment workflow submits index definitions before rolling out the services. Track the automatic readiness check in the deploy hardening follow-up. Runtime tests run in CI.
