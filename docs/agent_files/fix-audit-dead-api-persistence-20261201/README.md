# D01 product API persistence and public errors

| Finding | Change | Verification |
| --- | --- | --- |
| [F-023](../chore-audit-20261201-0350/report.md#finding-f-023) | Remove the six test-only document operations and the daily usage token counter. Fixtures call rating save and read, report publication, key rotation and revocation, and quota reservation. | Product API emulator checks for ownership, concurrent submissions and rotations, report deletion during a blob write, usage reservation, retry and refund. |
| [F-065](../chore-audit-20261201-0350/report.md#finding-f-065) | Remove nine unused public error codes from the registry, JSON schema, OpenAPI and generated web type. | Contract regeneration, schema enum equality and product web typecheck. |
| [F-066](../chore-audit-20261201-0350/report.md#finding-f-066) | Remove the unused product engine setting and its example variable. | Product API lint and configuration checks. |
| [F-138](../chore-audit-20261201-0350/report.md#finding-f-138) | Require an explicit matching owner on idempotency reads and deletes. Name each reset-email task using its opaque request key. | Emulator tests for owned, missing and mismatched records, plus email queue replay, retry and fallback tests. |

The API lint, contract generation and freshness check, web API type generation, web typecheck and diff whitespace check passed locally. The existing CI jobs cover emulator behavior. GitHub reported the automatic product staging and eval deploy workflows as manually disabled before the branch was pushed.
