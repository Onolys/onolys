# Code run — 2026-11-29 — 06 Task 9b recording and transcript inputs

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `0af61d31`; `git pull --ff-only` reported **Already up to date.**
Implementation/evidence commit: `06-api-by-feature: Task 9b — Delegate recording and transcript input routes`.

Read project AGENTS, mission, coding rules, dev-code, 06 PRD R1/R9 and Task 9. This is the input-route batch only. No TASKS edits, new branch/worktree, sub-agent, PR, push, deploy, tag, live provider or cloud service call.

## Changes and preservation

- `audio/uploads.py` owns recording format/size decisions, transactional staging replacement, stale signed-upload cleanup, guarded completion, retryable enqueue and interview upload transition, and canonical original recording reads. Its explicit dependencies are repository, blob store, optional queue and request correlation. Existing transition plans and blob operations retain their order and guards.
- `sessions/inputs.py` owns the direct-transcript session gate and synchronous storage/first-run sequence, readiness checks, speaker sampling and clinician selection, and confirmed transcript role projection. It uses explicit repository/blob/queue/settings values, the existing lifecycle transaction and first-run hook. No feature accepts FastAPI Request or application state.
- The owner/open check is shared in `sessions/lifecycle.py`; no stale-session settlement was added to these paths. Deleting sessions stay hidden. Transcript parsing lives in the existing leaf `transcription/transcript.py`, including empty-body, JSON/UTF-8 and inferred-role validation. It gains no sessions/pipeline/routes dependency. Persistence still uses its existing unique-blob write and atomic transition, with cleanup for the losing write.
- Routes retain all HTTP models/decorators/signatures and response projection, media/header extraction, bounded streaming, public transcript error formatting and private/no-store header. Synchronous validation/persistence run in the existing threadpool boundary. The existing first-run hook-observation test patches its new feature owner.
- New feature files are 113 and 114 lines; transcript remains 288 lines and lifecycle 266. Shared transcript/speaker limits now live in the package constants file.

## Test-first and focused evidence

Added a direct feature-level test proving normalized transcript persistence, unconfirmed role hiding, speaker confirmation and owner isolation using the real repository/emulator without a Request. Before extraction, collection failed with **ModuleNotFoundError: No module named 'onolys_api.sessions.inputs'**, `/tmp/task9b-red.log`.

The existing local Firebase CLI started Firestore and Auth with `api/firebase.json`, project `demo-onolys`, on `127.0.0.1:8080` / `127.0.0.1:9099` (`/tmp/task9b-emulators.log`). Test commands set both `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` and `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`; all providers use local fixtures.

Focused command:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/sessions/test_inputs.py api/tests/audio api/tests/transcription \
  api/tests/pipeline/test_first_run.py api/tests/sessions/test_cancel_race.py \
  api/tests/sessions/test_atomicity.py api/tests/test_t08_hardening.py \
  api/tests/test_t10_durability.py api/tests/test_public_contract.py \
  api/tests/test_contracts_cli.py api/tests/test_combined_integration.py -q --tb=short
```

The initial run completed with **371 passed, 3 failed, 4 warnings in 160.26s**, `/tmp/task9b-focused.log`. All three failures were the hook-observation parametrization still loaded with the former `routes.speakers.maybe_start_first_run` patch target. Its import/patch now targets `sessions.inputs.maybe_start_first_run`; the test had been loaded before that edit. The targeted verification:

```bash
uv run --no-sync --package onolys-api pytest api/tests/pipeline/test_first_run.py \
  -k confirm_same_speaker_no_write_and_attempts_start -q --tb=short
```

**3 passed, 42 deselected in 0.83s**, `/tmp/task9b-hook-owner.log`. All **374 selected cases** have passing evidence after the owner-reference correction; unrelated cases were not rerun. The four warnings are existing WebSockets/Uvicorn deprecations from durability tests.

Covers signed PUT content-type/size limits, replacing stale uploads, missing/deleted/foreign sessions, enqueue retry and completion idempotency, original/canonical reads, real ffmpeg validation, transcript text/JSON parsing and streamed-body limits, losing transcript writes, speaker sampling and state gates, role projection/cache headers, first-run ordering/concurrency/charging and runtime session-to-report flow. The suite excludes live/flaky tests by existing configuration.

## Structural and generated-contract evidence

- `/tmp/task9b-preservation.py` compares against `0af61d31`: **9 HTTP models and all route signatures, decorators/router/dependency assignments identical**. `/tmp/task9b-preservation.log`.
- `uv run --no-sync --package onolys-api ruff check api` → **All checks passed!**, `/tmp/task9b-ruff.log`.
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml` → **3 kept, 0 broken**, 354 files/2192 dependencies, `/tmp/task9b-imports.log`.
- OpenAPI regeneration, contract generator `--check`, and `npm --prefix web run gen:api` exit 0 (`/tmp/task9b-openapi.log`, `/tmp/task9b-contracts.log`, `/tmp/task9b-webgen.log`). Byte comparison using `git show 51dbd64b:<path>` verifies **23/23 generated artifacts identical**: OpenAPI, all 20 public schemas and both TypeScript declarations. The generated-file diff is empty.
- `git diff --check` passes. No new FastAPI dependency or broad application-context object enters feature code.

No design blocker or behavioral deviation. Other Task 9 routes, generator relocation, dev script and CI migration remain subsequent batches. Full lanes/coverage and the independent whole-sub-project review remain later gates.

Both locally started emulators shut down gracefully after SIGINT; completion is recorded in `/tmp/task9b-emulators.log`.
