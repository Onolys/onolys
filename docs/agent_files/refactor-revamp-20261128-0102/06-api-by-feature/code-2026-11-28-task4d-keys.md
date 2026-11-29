# Code run — 2026-11-28 — 06 Task 4d API keys

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting commit: `65dc1e03`; `git pull --ff-only` was already up to date.
Implementation: `183d1c344523b1a9becfda156847cc30c87f68e4` — `06-api-by-feature: Task 4d — Group API key identity and rotation`.

## Completed

Read the project AGENTS, mission, coding rules, 06 PRD R1/R5b/Task 4 and the 4a–4c evidence; applied the dev-code task-agent workflow within this already decided scope. No new worktree/branch, sub-agent, cloud call, PR, tag or deployment.

- Folded API-key generation, parsing, SHA-256 hashing and constant-time `hmac.compare_digest` matching into `auth/deps.py`; removed `auth/keys.py`. Auth implementation is now `verify.py` and `deps.py` (plus the existing package initializer).
- Moved rotation/revoke-active transactions and their shared in-transaction revoke into explicit `Db` functions in `auth/deps.py`. The implementation retains the existing owner-filtered query, collision-before-revocation check, atomic create, vendor transaction runner and concurrent rotation behavior. Repository methods temporarily delegate through local imports until Task 10; the Repo annotation is type-checking-only, avoiding the data/repository/auth import cycle.
- Moved key metadata/issue/revoke business into the same feature. The route now only delegates and builds the HTTP response. The same token-only dependency protects GET/POST/DELETE, public models remain `ApiKeyInfo`/`ApiKeyCreated`, date fields remain `datetime`, and only the issue response exposes the random secret.
- Moved auth policy and key-route suites under `tests/auth/`; moved the existing key CRUD and six-writer rotation invariant out of the mixed repository suite into `auth/test_keys.py`. Added direct data-client regression coverage for foreign ownership, collision rollback, uid mismatch, replacement and idempotent revoke. Shared bearer-header construction now lives in `tests/helpers/auth.py`; email tests and the mutation-test selection point to the new locations.

## Test-first evidence

Before implementation:

```bash
uv run --no-sync --package onolys-api pytest api/tests/auth/test_keys.py -q --tb=short
```

Collection failed with `ImportError: cannot import name 'revoke_active_api_keys' from 'onolys_api.auth.deps'`, establishing that the new explicit data-client entry points did not exist. Log: `/tmp/task4d-red.log`.

The first expanded collection after moving the policy suite also exposed an existing email-test import of the old test module. Both email consumers now use the shared helper; final whole-API collection succeeds.

## Verification

Local emulators were started with:

```bash
/tmp/fbt/node_modules/.bin/firebase emulators:start --config api/firebase.json \
  --only firestore,auth --project demo-onolys
```

Final focused gate:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 \
uv run --no-sync --package onolys-api pytest api/tests/auth api/tests/test_worker.py \
  api/tests/email api/tests/test_t08_hardening.py -q --tb=short
```

**149 passed in 26.10s**. Log: `/tmp/task4d-focused.log`. This includes actual rotation, foreign-owner/collision rollback, idempotent revoke, preserved six-writer concurrency, HTTP/token-only policy, unknown-key dummy-hash comparison, last-used metadata, the shared Firebase/Google verification paths and worker/email guards. No test failure or race was removed or weakened. Emulators were stopped cleanly after validation.

Focused unit/generated-contract checks without emulator environment variables:

```bash
uv run --no-sync --package onolys-api pytest api/tests/auth api/tests/test_openapi.py \
  api/tests/test_contracts_cli.py api/tests/test_public_contract.py \
  -m 'not firestore and not live and not flaky and not nightly' -q --tb=short
```

**25 passed, 29 deselected in 1.91s**. Log: `/tmp/task4d-unit-contracts.log`.

- `uv run --no-sync --package onolys-api pytest api --collect-only -q`: **1950/1952 collected, 2 deselected**, no errors (1.01s). Log: `/tmp/task4d-collection.log`.
- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **1 kept, 0 broken** (352 files, 2081 dependencies).
- `git diff --check`: pass.
- Both offline generators succeeded: `uv run --no-sync --package onolys-api python -m onolys_api.openapi` and `... python -m onolys_api.contracts`.
- Byte assertions over `api/openapi.json`, all 20 `docs/contracts/public/**` schemas, `web/src/api/schema.d.ts` and `web/src/api/report.d.ts` (**23 files**) match starting commit `65dc1e03` exactly. Against T0 `9267a759`, replacing only the two approved R10 description fragments in OpenAPI and the corresponding web comments produces the working bytes exactly; every other file is byte-equal. No generated file changed in this task.
- No `auth.keys` or old test-module import remains. No `AUTH_MODE`, `auth_mode`, `IdTokenVerifier`, `OidcVerifier` or `Bearer test:` remains in API code/tests.

## Deviations, follow-ups and limits

Task 4 is complete across usage `a1bb1528`, supported verifiers `c66af9be`, email `65dc1e03`, and API keys `183d1c34`. Next: **06 Task 5 audio/transcription**. Repository proxies remain deliberately temporary until Task 10, as specified by the incremental migration.

The literal Task 4 cross-tree grep is not zero: stale auth/test-bearer documentation remains in frozen `docs/architecture.md`, `docs/reference/{backend-api,configuration}.md` and `docs/testing/{fuzz-and-mutation,local-setup}.md`. Only the two owner-approved email/client-IP reference passages were editable in 4c; this task does not expand that exception. R10's only non-history residual is the 09-owned Terraform `email_rate_ttl` resource/collection. 09 also retains removal of stale deployment database env exports/settings. These ownership/freeze exceptions are recorded rather than hidden by the completion status.

No Task 4d blocker. No full-suite, aggregate coverage, hosted CI timing, under-five-minute job, independent sub-project review or deployment claim. Earlier retained hot-document tests exceeded five minutes locally; hosted timing remains unverified. 05/07 stay complete; 10 P1–P3 stay reviewed PASS, with Phase 4 waiting for merged 04/05/06 and `engine-v1`. No owner-only action is newly required by this task.
