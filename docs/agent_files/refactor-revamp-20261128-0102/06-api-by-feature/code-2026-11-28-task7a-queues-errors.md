# Code run — 2026-11-28 — 06 Task 7a task queues and errors

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `bfdc3572e23fcd05dcf192964a95c545a5389c73`; `git pull --ff-only` reported already up to date.
Implementation commit message: `06-api-by-feature: Task 7a — Group task queues and error mapping`.

Read AGENTS, mission, coding rules, dev-code, 06 PRD R1/R2b/R3 and Task 7. This is the delegated first focused Task 7 batch. No new worktree, branch, PR, push, deployment, sub-agent, live provider or TASKS edit.

## Changes

- Moved `jobs/queue.py` into `tasks/queue.py`, preserving both CloudTasksQueue and the existing InProcessQueue. Task names, retries, deadlines, FIFO draining, nested enqueue behavior, scheduling, Cloud Tasks name deduplication, and email reset payload/idempotency semantics retain their existing implementations.
- Moved `adapters/error_map.py` into `tasks/errors.py`, together with `Cancelled`, `TaskError`, `PermanentError`, `UploadFailedError`, `RetryableError` and `RETRYABLE_CODES` from the worker. Every consumer imports these names from their sole owner. The lazy AdapterError classification import remains to avoid a dependency cycle.
- Moved task kind Literal and its ordered KINDS tuple, the 600-second Cloud Tasks deadline and the existing 480-second evaluation deadline into API constants. Retry/lease consumers import existing constants directly. TaskPayload's named model, fields, ordering, defaults, Literal values and serialized wire shape remain unchanged.
- Repointed API source, tests and the validation measurement tool; removed both original modules without compatibility modules or aliases. Existing worker/error tests now live in `tests/tasks/`, and their shared test-helper consumers use the new locations.
- Added an import-linter contract forbidding tasks imports of routes and sessions. The pipeline package does not exist yet; import-linter rejects a forbidden module that does not exist, so Task 7b must extend this contract when it creates pipeline. Neither new task module imports routing, sessions or pipeline.
- `TaskRunner`, TaskContext, handler registration, app composition, claims and session-side failure/refund policy retain their existing definitions and behavior. Their remaining relocation/extraction belongs to Task 7b.

## Test-first evidence

Before creating the new modules, repointed existing queue/error tests to the intended tasks paths and ran collection. It failed with `ModuleNotFoundError: No module named 'onolys_api.tasks'` for both files. Evidence: `/tmp/task7a-red.log`. No new behavior was introduced, so existing queue/retry/deduplication/error/email assertions remain the behavior oracle.

## Verification

Started the real local Firestore and Auth emulators using:

```bash
/tmp/fbt/node_modules/.bin/firebase emulators:start --config api/firebase.json \
  --only firestore,auth --project demo-onolys
```

Focused gate, with `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` and `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`:

```bash
uv run --no-sync --package onolys-api pytest api/tests/tasks \
  api/tests/test_retry.py api/tests/email/test_delivery.py \
  api/tests/test_failure_kind.py api/tests/test_t10_durability.py \
  api/tests/test_logging.py api/tests/test_logging_context.py \
  api/tests/sessions/test_cancel_logging.py api/tests/test_public_contract.py \
  api/tests/test_contracts_cli.py -q --tb=short
```

**368 passed in 32.96s**, with four existing websocket deprecation warnings. Evidence: `/tmp/task7a-focused.log`. Includes queue names, Cloud Tasks deadlines/OIDC/delay/deduplication, InProcessQueue dedup/retry/background delivery, worker retry/lease/claim counters, user retries, error classification and public logging, reset-email naming/idempotency/delivery, and contract tests.

Additional checks:

- AST comparison against `bfdc3572`: every queue/payload class and function is unchanged; all remaining worker definitions are unchanged; every moved worker exception and original error-map definition is unchanged. TaskPayload model JSON schema and representative reset-email serialized JSON are identical; KINDS ordering is identical.
- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**, `/tmp/task7a-ruff.log`.
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **3 kept, 0 broken**, 350 files and 2123 dependencies; `/tmp/task7a-imports.log`.
- Whole API collection only: **1975/1977 collected, 2 deselected in 1.17s**; `/tmp/task7a-all-collection.log`.
- Both offline generators (`python -m onolys_api.openapi`, `python -m onolys_api.contracts`, same uv prefix) and `npm --prefix web run gen:api` succeeded. Compared all **23** generated files byte-for-byte to `51dbd64b`: API OpenAPI, 20 public schemas, web API declarations and report declarations all match. `/tmp/task7a-contracts.log`. No generated file changed.
- Old queue/error-map import paths have no hits in API source/tests/tools or CI. `git diff --check` passes. New task source modules stay below the approximate 300-line guidance (queue 176, errors 198).

## Remaining work and limits

Task 7a is complete. Task 7 is still in progress: runner and claims, handler/mode tables, pipeline/start/retry extraction, validated-adapter retirement and report-schema recheck remain for the next focused batches. Add pipeline to the tasks forbidden-import contract once the package exists. Independent sub-project review, full lanes/coverage, hosted timing, final tag and shipping remain later gates. No owner-only blocker was found. No TASKS status or other planning document was changed.
