# Code run — 2026-11-28 — 06 Task 7d evaluation starts and retries

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `bd25df03`; `git pull --ff-only` reported already up to date.
Commit message: `06-api-by-feature: Task 7d — Group evaluation starts and retries`.

Read AGENTS, mission, coding rules, dev-code, 06 PRD R1/R2a/R2b and Task 7, and Task 6c/7c evidence. This is the delegated start/retry batch. No new branch/worktree, sub-agent, PR, push, deployment, live provider call or TASKS edit.

## Changes

- Moved `jobs/first_run.py` to `pipeline/start.py` with `git mv`, then grouped the existing manual-start and retry use cases there. Explicit repository, queue, settings, preset resolver, blobs, owner and request ID replace FastAPI Request/app access. Direct callers use these dependencies directly; there is no application-state DTO or compatibility entrypoint. The shared public RunRequest, RunSessionRef and RunStarted model declarations retain their names and field order.
- Run/session routes retain their HTTP decorators, Pydantic response shapes, request metadata and response projection. App composition and rating/speaker/transcript routes now import the first-run hook from its owning feature. Transcription and tasks retain injected hooks and no pipeline dependency. Mode consolidation remains Task 7e.
- `pipeline/reservations.py` owns the single implementations of start_first_run, start_run and retry_step on Db. The repository delegates until Task 10. These use native shared transaction execution, data paths, usage decisions and session entry/error helpers. Existing exclusive run creation, final-rating selection, transcript hash/language snapshot, input defaults and span handling, usage reservation/refund and retry-count ordering are preserved.
- Reservation transactions check existing status-mirror ownership with the shared owned reader before any write. A missing mirror is still recreated. Nine direct emulator cases cover foreign session/status owners and missing status mirrors across automatic/manual starts and step retries, checking no cap slot, run or retry leaks.
- Automatic gate, free-interview accounting, held-cap repair, enqueue compensation, request IDs, retry task names, errors and logs retain their behavior. Added two direct retry cases proving that existing original audio permits validation after staging expires, including when upload metadata is absent. The direct creation case now runs without building an app and checks caller-supplied run and request IDs.
- Mirrored first-run/start/retry/create/input-snapshot tests into tests/pipeline and repointed consumers and mutation selection. Two existing create-run assertions referenced the already-removed private repo._run_ref helper; they now read the stored documents using shared paths.

## Test-first evidence

Before creating the new feature module, repointed the direct-creation test to the intended pipeline import. Collection failed with ModuleNotFoundError for onolys_api.pipeline.start, `/tmp/task7d-red.log`. Final direct creation gate: **4 passed in 0.60s**, `/tmp/task7d-direct-final.log`.

The initial small direct/ownership gate had **11 passed, 2 failed**: both failures were the stale private repo._run_ref test calls noted above. They were corrected to shared data paths before the final focused gate.

## Verification

Started the actual local Firestore and Auth emulators with existing firebase-tools, api/firebase.json and demo-onolys on 127.0.0.1:8080/9099. All behavior commands use FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 and FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099. Providers use local fixtures; no paid/live calls.

Focused command from the worktree root:

```bash
uv run --no-sync --package onolys-api pytest api/tests/pipeline api/tests/usage \
  api/tests/sessions/test_progress.py api/tests/sessions/test_cancel_session.py \
  api/tests/sessions/test_cancel_race.py api/tests/test_failure_kind.py \
  api/tests/test_rating.py api/tests/transcription/test_transcript_upload.py \
  api/tests/test_contracts_cli.py api/tests/test_public_contract.py \
  api/tests/test_acceptance_flow.py \
  api/tests/test_firestore_cross_instance.py::test_cross_instance_concurrent_reservations_never_exceed_the_cap \
  -n 2 -q --tb=short
```

**563 passed in 168.13s (0:02:48)**, `/tmp/task7d-focused.log`. Includes automatic/manual start races, cap and active-slot invariants, the cross-instance concurrent reservation invariant, retry caps and queue compensation, stored input snapshots, explicit-null/default spans, progress/status mirrors, preview acceptance flow, rating/transcript hooks and CLI contract consumers.

Additional final direct retry/original-audio and logging gate:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/pipeline/test_retry.py::test_validate_retry_uses_existing_original_after_staging_is_gone \
  api/tests/test_logging.py -q --tb=short
```

**17 passed in 3.05s**, `/tmp/task7d-extra.log`.

- Ruff: `uv run --no-sync --package onolys-api ruff check api` → **All checks passed!**, `/tmp/task7d-ruff.log`.
- Import-linter from api/: `uv run --no-sync --package onolys-api lint-imports pyproject.toml` → **3 kept, 0 broken**, 353 files and 2159 dependencies, `/tmp/task7d-imports.log`.
- Final whole API collection only: **1988/1990 collected, 2 deselected in 0.87s**, `/tmp/task7d-collection-final.log`.
- Both offline API generators (`python -m onolys_api.openapi`, `python -m onolys_api.contracts`, with the same uv prefix) and web `npm run gen:api` succeeded. All **23/23 generated files are byte-identical to 51dbd64b**: OpenAPI, 20 public schemas and both TypeScript declarations. No generated file changed.
- No jobs.first_run imports or route-owned create_run/begin_run consumers remain in api source/tests. No pipeline feature imports routes or FastAPI Request. `git diff --check` passes.

## Layout and handoff

The explicitly allowed reservations.py keeps the cohesive use-case module at **249 lines** and its transactions at **256 lines**, without duplicating transaction logic. Existing-status owner refusal makes the R2 ownership requirement explicit; absent-status repair and all normal public shapes remain unchanged. No other scope deviation or owner-only blocker.

Task 7e owns the app service-mode table. Aggregate coverage, full lanes, sub-project review, hosted CI timings, final TASKS bookkeeping and shipping remain later gates; none is claimed here.
