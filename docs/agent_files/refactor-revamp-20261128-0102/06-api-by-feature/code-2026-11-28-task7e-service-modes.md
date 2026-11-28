# Code run — 2026-11-28 — 06 Task 7e service modes

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `4b5d3e4853d80e8fcda0098ad1fa091d8c962869`; `git pull --ff-only` reported **Already up to date.**
Implementation/evidence commit message: `06-api-by-feature: Task 7e — Register service modes from one table`.

Read project AGENTS, mission, coding rules, dev-code, 06 PRD R1/R6, Task 7 and all four preceding Task 7 artifacts. No new branch/worktree, sub-agent, PR, deployment or live/cloud provider request.

## Changes

- One explicit `SERVICE_MODES` table selects the ordered public router/dependency registrations, task runner setup, in-process queue policy, voice relay setup and real-provider preset loading. A small immutable ServiceMode structure names these responsibilities. Public router registration now loops that shared ordered tuple; each route retains its existing handler and dependencies.
- API, worker and combined retain all public routers. Worker and combined retain the existing sole seven-kind task handler table, task routes, sweeps and allowed-caller/OIDC behavior. Combined preview still rejects unauthenticated task delivery when no invoker is configured. Voice retains its socket, health route, local OpenAPI behavior and existing startup dependencies without constructing the worker providers.
- Preserved API startup's preset parsing without LLM keys, worker/combined startup's key checks, lazy auth-email construction, local docs and signed URL routes, health payloads, CORS and middleware/dependency order. No settings validation or task-handler implementation changed. HTTP middleware extraction stays Task 9.
- Added 11 real-app mode cases. They exercise public route groups, queue/runner ownership and exact task-kind membership, task payload mismatch and sweep dispatch (including the named sweep preceding the generic task route), hidden worker schema, local docs, valid signed reads and bad-signature refusal, and actual websocket refusal codes. Real-provider cases prove route loading is skipped only by voice and deployed API starts without inference keys while worker/combined fail without them. These tests call the production app and clients; no alternate registration implementation or fake provider is added.

## Test-first characterization

The first four route/runner cases passed against the previous implementation before the table was introduced: **4 passed in 1.86s**, `/tmp/task7e-characterize.log`.

After extending the matrix, the complete final test file was also run against the exact original app from `4b5d3e48` before restoring the table implementation: **11 passed in 1.08s**, `/tmp/task7e-before-final.log`. This is a behavior-preserving refactor, so the tests intentionally pass against the previous app rather than asserting a new implementation shape. Test-authoring corrections were a wrong password-reset path and expecting ConfigError rather than the existing FileNotFoundError for a missing routes file; neither required a product behavior change.

## Verification

Started real local Firestore and Auth emulators with existing firebase-tools, api/firebase.json and demo-onolys; behavior tests use `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` and `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`. Inference and voice use local fixtures or startup-only configuration checks; no paid/live calls.

Final focused command from the worktree root:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/test_service_modes.py api/tests/tasks \
  api/tests/pipeline/test_staging_presets.py api/tests/test_config.py \
  api/tests/test_healthz_cors.py api/tests/test_acceptance_flow.py \
  api/tests/test_combined_integration.py api/tests/test_quickstart.py \
  api/tests/test_internal_docs.py api/tests/test_voice.py \
  api/tests/test_voice_relay.py api/tests/test_voice_relay_gaps.py \
  api/tests/test_voice_clock.py api/tests/test_logging_context.py \
  api/tests/test_contracts_cli.py api/tests/test_public_contract.py \
  -n 2 -q --tb=short
```

**492 passed, 62 warnings in 22.04s**, `/tmp/task7e-final-focused.log`. Warnings are existing websockets/uvicorn deprecations. The earlier focused gate, before adding the real-provider cases and preset-file tests, passed **473 tests in 23.73s**, `/tmp/task7e-focused.log`.

- `uv run --no-sync --package onolys-api ruff check api` → **All checks passed!**, `/tmp/task7e-ruff-final.log`.
- From api/, `uv run --no-sync --package onolys-api lint-imports pyproject.toml` → **3 kept, 0 broken**; 354 files and 2173 dependencies, `/tmp/task7e-imports.log`.
- `uv run --no-sync --package onolys-api pytest api/tests --collect-only -q` → **1999/2001 tests collected (2 deselected) in 0.82s**, `/tmp/task7e-collection.log`.
- Both offline API generators (`python -m onolys_api.openapi` and `python -m onolys_api.contracts`, same uv prefix) and web `npm run gen:api` succeeded. Direct byte comparisons of OpenAPI, all 20 public schemas and both TypeScript declarations against `git show 51dbd64b:<path>` reported **23/23 generated files byte-identical to 51dbd64b**. No generated file changed.
- `git grep -nE 'Engine\.validate|validates_output|evaluate_validated|report\.local' -- api engine` has no hits. These duplicate validation/schema seams were removed in Task 7c, not recreated here.
- `git diff --check` passes. Config, queue, task handler table, HTTP middleware implementations and all route modules are unchanged by this batch.

## Limits and handoff

No owner-only blocker or behavior deviation. Task 7's five implementation batches are complete; the separate checkpoint records their SHAs and marks Task 7 done. Next is Task 8 voice/rating grouping. Repository delegates and old adapter/storage composition remain scheduled for Task 10. Full lanes/aggregate coverage, independent sub-project review, hosted CI timing and shipping remain later gates. The existing integration branch fast-forward push is explicitly authorized; no PR is opened.
