# Code run — 2026-11-28 — 06 Task 7b task runner and claims

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `e1c72ec7e74e94c43d107320fecafbb905579d1f`; `git pull --ff-only` reported already up to date.
Implementation/evidence commit message: `06-api-by-feature: Task 7b — Group task execution and registration`.

Read AGENTS, mission, coding rules, dev-code, 06 PRD R1/R2b/R6, Task 7 and prior Task 7a evidence. This is the delegated runner/claims batch. No branch/worktree creation, PR, push, deployment, sub-agent, live provider call or TASKS edit.

## Changes

- Moved `jobs/worker.py` to `tasks/runner.py` and `routes/tasks.py` to `tasks/routes.py`; removed both old modules without compatibility wrappers. Updated every source, test and measurement-tool caller.
- Moved `Claim`, its lease/attempt decision and the two Firestore claim transactions into `tasks/claims.py`. These accept explicit `Db` and use the shared vendor-backed `in_transaction`. Existing repository methods delegate to them; the now-unused `_run_ref` helper was deleted. The repository protocol references the task-owned claim type only for annotations, avoiding a runtime data/protocol import cycle.
- Added the sole seven-entry kind-to-HandlerSpec table in `tasks/handlers.py`. The composition root passes actual feature handler functions into that table. `TaskRunner` accepts the resulting mapping and the session advancement function; registration methods and the app's seven register calls are gone. Handler and HandlerSpec have one owner in the handlers module.
- Injected sweep execution from app composition. Task HTTP code keeps its local/test bypass, Google OIDC check, retry-header parsing, path/payload validation and hidden routes. Sweep uses the current app state clients, settings and clock as before.
- Preserved the runner's claim lease, claim-count retry budget, worker deadline, log context/stage, cancellation/deletion outcomes, failed-run usage release and session failure bookkeeping. Existing tests now supply handler mappings, with deliberate fixture overrides/removal of transcribe retained through the same mapping.
- Moved all six existing claim/lease/ownership/concurrency tests into `tests/tasks/test_claims.py`, retaining the existing repository/blob/seed behavior. Added a table test that uses distinct handler functions to check each binding and claim/completion policy.
- Renamed the existing import-linter task contract to cover the whole feature. It prohibits direct routes/sessions imports across all task submodules. Pipeline does not exist yet, so that prohibition remains for the later pipeline batch as instructed.

## Test-first evidence

Repointed the existing worker tests to the intended handlers/runner imports and added the table policy test before creating those modules. Collection failed with `ModuleNotFoundError: No module named 'onolys_api.tasks.handlers'`, `/tmp/task7b-red.log`.

An initial broad run identified remaining helper references to the former private `_registry`; those callers were updated while preserving their deliberate fixture behavior, then the focused gate was restarted from fresh collection. The initial interrupted run is recorded in `/tmp/task7b-focused.log`; the final gate below is green.

## Verification

Started real local Firestore and Auth emulators with:

```bash
/tmp/fbt/node_modules/.bin/firebase emulators:start --config api/firebase.json \
  --only firestore,auth --project demo-onolys
```

Final focused gate, with `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` and `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`:

```bash
uv run --no-sync --package onolys-api pytest api/tests/tasks \
  api/tests/test_retry.py api/tests/email/test_delivery.py \
  api/tests/test_failure_kind.py api/tests/test_t10_durability.py \
  api/tests/test_logging.py api/tests/test_logging_context.py \
  api/tests/sessions api/tests/audio api/tests/transcription \
  api/tests/test_combined_integration.py api/tests/test_public_contract.py \
  api/tests/test_contracts_cli.py -q --tb=short -x
```

**913 passed, 4 warnings in 116.20s (0:01:56)**. The warnings are existing websocket deprecations. Evidence: `/tmp/task7b-final-focused.log`. Covers worker retry/lease/claims, queue delivery/deduplication/deadlines, OIDC and HTTP header contracts, reset-email delivery, cancellation/deletion/sweep and usage cleanup, stable upload/transcription fixtures, combined mode, public contracts and logging.

Additional checks:

- AST comparison against the starting checkpoint: TaskContext, TaskResult and all delivery/claim/retry/cancel/record/error methods unchanged; the failure method differs only by injected `self.advance`. Claim result/decision and both transaction callback bodies are unchanged. Task route validation, retry-header parsing, responses and OIDC bodies are unchanged. `/tmp/task7b-ast.log`.
- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**, `/tmp/task7b-ruff.log`.
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **3 kept, 0 broken**, 353 files and 2161 dependencies; `/tmp/task7b-imports.log`.
- Whole API collection only: **1976/1978 tests collected (2 deselected) in 0.74s**, `/tmp/task7b-all-collection.log`. The one added test is the handler-table policy test.
- Both offline generators (`python -m onolys_api.openapi`, `python -m onolys_api.contracts`, with the same uv prefix) and `npm --prefix web run gen:api` succeeded. Compared all **23** generated files byte-for-byte to `51dbd64b`: API OpenAPI, 20 public schemas and both web declarations match. `/tmp/task7b-contracts.log`. No generated contract file changed.
- No old worker/task-route imports or task `.register` calls remain in source, tests or tools. `git diff --check` passes.

## Deviations, remaining work and limits

The focused batch adds `tasks/claims.py` alongside the named runner/handlers modules: keeping the explicit Db transactions separate leaves runner at 272 lines, claims at 86, handlers at 44 and routes at 65, within the approximate 300-line guidance. This changes file grouping only, not the claim rules.

Task 7b is complete. Pipeline/start/retry extraction, validated-adapter retirement, report-schema recheck and the app mode table remain later Task 7 batches. Add pipeline to the forbidden-import contract when its package exists. Whole-sub-project independent review, full lanes/coverage, hosted timing, final tag and shipping remain later gates. No owner-only blocker was found. No TASKS status or other planning document was changed.
