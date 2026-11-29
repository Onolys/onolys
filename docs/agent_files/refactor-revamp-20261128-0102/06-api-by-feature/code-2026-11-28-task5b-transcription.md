# Code run — 2026-11-28 — 06 Task 5b transcription

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting commit: `c6229a3c`; `git pull --ff-only` was already up to date.
Commit message: `06-api-by-feature: Task 5b — Group transcription providers and transcript handling`.

## Completed

Read AGENTS, mission, coding rules, 06 PRD R1/R2b/Task 5 and Task 5a evidence; applied the dev-code task-agent workflow within this supplied scope. No new branch/worktree, sub-agent, push, PR, deployment or live-provider call. `TASKS.md` is unchanged.

- Moved `jobs/transcribe.py` into `transcription/transcribe.py`; grouped provider selection, the fixture provider and `RealStt` registry in `transcription/providers.py`; combined transcript upload validation, label parsing, language validation/resolution and atomic storage in `transcription/transcript.py`. Deleted the former flat/store/parser/provider modules and updated all callers, shared imports and module references. No old import shim remains.
- Kept the existing Chirp SDK request/response/operation implementation together in `transcription/google_chirp.py` (190 lines), reached through the grouped provider entry point. Combining that implementation with the 238-line provider registry/fixture/selection feature would exceed the approximate 300-line guidance. Existing neutral types, canonical audio reference and the word-to-turn base implementation share the existing package initializer (195 lines); that avoids a registry/Chirp circular import and adds no abstraction or new base module. The worker and transcript modules are each 267 lines.
- Preserved wrapped provider/handle JSON, inner Chirp handles, registered keys, lazy SDK behavior, language/model precedence, request options/kwargs, synthetic turn order/timing/speakers, fixture delays/failure hints and provenance. The default fixture reads the SAME packaged synthetic `transcript.json` through public `Engine.load("miti").folder`; it neither imports `api.engines` nor copies fixture data.
- The worker factories require settings, clients and injected active-session/advance/first-run hooks. `app.py` binds the existing hooks and its configured first-run gate. Transcript storage receives the existing transition-plan policy from its route (or direct test). No transcription module reads `Settings()` or the process environment, or imports routes, sessions, pipeline or the API engine loader. Provider config resolution takes the routes-file location explicitly from `PresetResolver`, keeping adjacent-provider-file and packaged-default precedence. The new import-linter contract forbids the current routing/application/lifecycle owners directly; their future renames remain Tasks 6/7.
- Kept submit-once/resume-only polling, queued-next-poll ordering, elapsed caps and completion-at-deadline handling, cancellation/deletion checks, evidence/speaker checks, first-run invocation, canonical FLAC lazy download/cache, safe parsing errors, uploaded/stored language selection and unique losing-upload blob cleanup. Relevant shared limits/fixture markers now have one definition in API constants.
- Moved eight behavior-test modules into `tests/transcription/` and extracted reusable worker/upload setup into `tests/helpers/`. Added pure locale acceptance/rejection and stored-language precedence cases. Updated cancellation-race coverage to inject the actual racing advance hook. The retained concurrent retry test now provisions its Auth-emulator token once before its barrier, so it races the retry transaction rather than two account creations; the first focused run exposed a `DUPLICATE_LOCAL_ID` setup race before its retry assertion. No product retry semantics changed.

## Test-first evidence

```bash
uv run --no-sync --package onolys-api pytest api/tests/test_real_stt.py -q --tb=short
```

The test was first pointed at the grouped provider interface and failed collection with `ModuleNotFoundError: onolys_api.transcription.providers`. Log: `/tmp/task5b-red.log`.

The explicit routes-file selection test was changed before adding the parameter:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/transcription/test_stt.py::test_packaged_default_and_routes_file_dir -q --tb=short
```

It failed with `TypeError: locate_config_file() got an unexpected keyword argument 'routes_file'`; it passes in the final pure gate. Log: `/tmp/task5b-selection-red.log`.

## Verification

Local Firestore/Auth emulators ran with existing Firebase tooling:

```bash
/tmp/fbt/node_modules/.bin/firebase emulators:start --config api/firebase.json \
  --only firestore,auth --project demo-onolys
```

Pure STT/provider/locale/parser and safe-log checks (without emulator environment variables):

```bash
uv run --no-sync --package onolys-api pytest api/tests/transcription \
  api/tests/test_adapters.py api/tests/test_safe_log.py \
  -m 'not firestore and not live and not flaky' -q --tb=short
```

**132 passed, 67 deselected in 2.27s**, `/tmp/task5b-unit-final.log`.

Focused behavior gate with `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` and `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`:

```bash
uv run --no-sync --package onolys-api pytest api/tests/transcription \
  api/tests/test_real_flow.py api/tests/test_first_run.py api/tests/test_retry.py \
  api/tests/test_cancel_workers.py api/tests/test_session_atomicity.py \
  api/tests/test_progress_fields.py api/tests/test_run_artifacts.py \
  api/tests/test_coded_span_api.py api/tests/test_public_bodies_forbid.py \
  api/tests/test_t08_hardening.py api/tests/test_t10_durability.py -q --tb=short
```

**399 passed, 4 warnings in 155.26s (2m35s)**, `/tmp/task5b-focused-final.log`.

Additional gates with the same emulator variables:

```bash
uv run --no-sync --package onolys-api pytest api/tests/test_combined_integration.py \
  api/tests/test_sessions.py api/tests/test_staging_presets.py api/tests/test_acceptance_flow.py \
  api/tests/audio/test_integration.py api/tests/test_adapters.py api/tests/test_error_map.py \
  api/tests/test_safe_log.py -q --tb=short
```

**283 passed in 21.10s**, `/tmp/task5b-app.log`. Includes combined mode, staging/preview stub-to-report, actual ffmpeg canonical-audio integration and error mapping.

After making routes-file selection explicit, reran `test_sessions.py` and `test_staging_presets.py`: **48 passed in 5.31s**, `/tmp/task5b-selection-final.log`.

After extracting the shared setup and injecting cancellation policy, reran all transcription-handler tests plus the cancellation backstop and concurrent retry invariant: **50 passed in 8.54s**, `/tmp/task5b-hooks-final.log`.

- Schema/contract tests (`test_openapi.py`, `test_contracts_cli.py`, `test_public_contract.py`, `-m 'not firestore and not live and not flaky and not nightly'`): **13 passed, 9 deselected in 1.81s**.
- Whole API collection: **1967/1969 collected, 2 deselected**, no errors (0.72s), `/tmp/task5b-collection-final.log`.
- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **2 kept, 0 broken** (347 files, 2057 dependencies), `/tmp/task5b-imports-final.log`.
- Both offline generators passed: `uv run --no-sync --package onolys-api python -m onolys_api.openapi` and `python -m onolys_api.contracts` with the same prefix. All **23** generated OpenAPI/public-schema/web-declaration files are byte-exact against `51dbd64b`.
- `git diff --check` and staged equivalent pass; runtime old-module imports are gone. The remaining `test_transcript_stored_inputs` grep hit is a behavior-test name, not a legacy module import. The four focused-gate warnings are dependency websocket deprecations. Emulators stopped after validation.

## Boundaries and remaining gates

No Task 5b blocker. Session transitions/active-session policy, first-run/usage gating, worker/task ownership and orchestration retain their existing implementation and remain Tasks 6/7. The frozen documentation refresh remains in its owning later task. No whole-suite, aggregate coverage, hosted CI/timing or independent sub-project-review claim; the orchestrator owns Task 5 bookkeeping and subsequent review/shipping gates.
