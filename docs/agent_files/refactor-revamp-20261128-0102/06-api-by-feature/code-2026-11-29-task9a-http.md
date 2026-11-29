# Code run — 2026-11-29 — 06 Task 9a HTTP grouping

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `89eae241`; `git pull --ff-only` reported **Already up to date.**
Implementation/evidence commit: `06-api-by-feature: Task 9a — Group HTTP middleware and documentation routes`.

Read project AGENTS, mission, coding rules, dev-code, 06 PRD R1/R6/R8 and Task 9. This is the HTTP grouping batch only. No TASKS edits, new branch/worktree, sub-agent, PR, push, deploy, tag, live provider or cloud service call.

## Changes and preservation

- `git mv` first, then combined `client_info.py` with the existing request correlation, body-limit, no-store, request logging, CORS and common error handlers in `http.py`. The two client-metadata callers and two direct middleware test imports use the new owner. Old modules and forwarding aliases are absent.
- `create_app` calls `install_http` at the same point. The exact middleware registration order remains NoStore, BodyLimit, ContractCORS, RequestLog, RequestId, then error handlers. Effective request order, dependency binding, error status/message formatting, request-id validation/echo, client-version sanitization, log content filtering, CORS settings and transcript/local-blob body exemptions are unchanged. `logs.py` is untouched.
- `docs.py` moved to `routes/docs.py`; the static root now resolves one package level above `routes/`, serving the same vendored JavaScript file. HTML, quickstart text, URL paths, local/test availability, hosted 404s and schema error decoration remain unchanged. `create_app` retains the single cached error-schema decoration. No runtime dependency on developer tools was introduced.
- Docs tests moved to `tests/routes/test_docs.py`; other app-level tests remain at the root. The mutation configuration follows the middleware into `http.py`; docs are already covered by its `routes/*` exclusion.
- `app.py` is **263 lines**, `http.py` **321 lines**. The shared HTTP policies stay cohesive, within the rules' approximate 300-line guidance. The factory, existing `ServiceMode` class and router/mode tables are preserved.

## Test-first and focused evidence

The existing middleware tests were updated to import the new owner first. `uv run --no-sync --package onolys-api pytest api/tests/test_logging_context.py --collect-only -q` failed collection with **ModuleNotFoundError: No module named 'onolys_api.http'** before extraction (`/tmp/task9a-red.log`).

The existing local Firebase CLI started Firestore and Auth with `api/firebase.json`, project `demo-onolys`, on `127.0.0.1:8080` / `127.0.0.1:9099` (`/tmp/task9a-emulators.log`). Both test commands below set:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080
FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099
```

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/test_logging_context.py api/tests/test_logging_e2e.py \
  api/tests/test_logging.py api/tests/test_structured_logging.py \
  api/tests/test_errors.py api/tests/test_healthz_cors.py \
  api/tests/routes/test_docs.py api/tests/test_service_modes.py \
  api/tests/test_config.py api/tests/test_combined_integration.py \
  api/tests/test_public_contract.py api/tests/test_contracts_cli.py -q --tb=short
```

**211 passed in 19.17s**, `/tmp/task9a-focused.log`. Covers correlation/context reset and privacy, sanitized validation errors and status formatting, streamed and declared oversized bodies, headers/cache/CORS, local/hosted docs and vendored JS, all four service modes, default settings and deployed preview startup, combined HTTP startup and schema contract assertions.

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/sessions/test_sessions.py api/tests/voice/test_interviews.py \
  api/tests/transcription/test_transcript_upload.py api/tests/test_blob_store.py \
  api/tests/test_acceptance_flow.py api/tests/tasks/test_worker.py -q --tb=short
```

**148 passed in 23.24s**, `/tmp/task9a-callers.log`. Covers both persisted client-info callers, metadata sanitation/provenance, transcript body exemption and valid-prefix protection, signed local blob routes, complete local and PR-preview-settings session-to-report flows and task/runner mode wiring. Total focused checks: **359 passed**, no warnings reported.

## Structural and generated-contract evidence

- `/tmp/task9a-preservation.py` compares ASTs against `89eae241`: **11 moved HTTP/client definitions and 4 policy constants unchanged**. Middleware installation and error-handler order are exact; `create_app` is exact after replacing the old installation block with its installer call; `ServiceMode` and both router/mode tables are exact. All docs AST content is exact except the corrected static-root assignment. Output: `/tmp/task9a-preservation.log`.
- `uv run --no-sync --package onolys-api ruff check api` → **All checks passed!**, `/tmp/task9a-ruff.log`.
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml` → **3 kept, 0 broken**, `/tmp/task9a-imports.log`.
- `uv run --no-sync --package onolys-api python -m onolys_api.openapi`, `uv run --no-sync --package onolys-api python -m onolys_api.contracts --check`, and `npm --prefix web run gen:api` all exit 0 (`/tmp/task9a-webgen.log` for web generation). Existing generator entrypoints remain for the next Task 9 batch.
- Byte comparison with `git show 51dbd64b:<path>` verifies **23/23 generated artifacts identical**: OpenAPI, all 20 public schemas and both TypeScript declarations, `/tmp/task9a-artifact-bytes.log`. Generated-file diff is empty.
- `git diff --check` passes. No old Python module imports or app middleware imports remain.

Both locally started emulators shut down gracefully after SIGINT; completion is recorded in `/tmp/task9a-emulators.log`.

No blocker or behavioral deviation. Generator relocation, dev script and CI migration remain the next Task 9 batch. Full lanes/coverage and the independent whole-sub-project review remain later gates; this checkpoint makes no claims about hosted CI timings or deployment.
