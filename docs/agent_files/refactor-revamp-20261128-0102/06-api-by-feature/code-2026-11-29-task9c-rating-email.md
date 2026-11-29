# Code run — 2026-11-29 — 06 Task 9c rating and email routes

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `cbec53f4`; `git pull --ff-only` reported **Already up to date.**
Implementation/evidence commit: `06-api-by-feature: Task 9c — Delegate rating and email handling`.

Read project AGENTS, mission, coding rules, dev-code, 06 PRD R1/R9/R10 and Task 9. No TASKS edits, new branch/worktree, sub-agent, PR, push, deploy, tag, live auth/email provider or cloud service call.

## Changes and preservation

- `rating/cards.py` owns draft/final checks, validation-error projection, stored revision metadata, no-rating decisions, the atomic guarded revision/session/status write, first-run callback and latest-final/newer-draft selection. It receives explicit repository, queue, settings, identity and request correlation. It reuses `sessions.lifecycle.owned_open`, `transition_plan`, the existing rating validator and the first-run hook. Card JSON, schema version, timestamps, issue ordering/capping, error text and transaction/callback order are preserved. The rating issue count joins the existing package constants; child paths use the existing path composer.
- `email/service.py` owns verification delivery outcomes and public 503 conversion, reset enqueue/fallback decisions and stable fallback delivery keys, and fallback delivery/logging. All three failure paths use its existing `_failure_fields` helper, extended to preserve generic-exception handling. Worker retry/final-attempt decisions, opaque independent request keys and provider idempotency remain unchanged. Routes retain HTTP models/decorators, dependency resolution and background scheduling.
- Residual route sweep: run/report reads reuse the existing ownership/deleting helper. Upload-limit preset resolution, duration fallback/logging and interview tolerance calculation move into existing `audio/rules.py`; its route only constructs the HTTP response. A type-only preset import avoids the existing presets-to-audio runtime dependency cycle. Session creation/lifecycle, audio/transcript/speaker input, run start/retry, usage, API keys and interview mutations already delegate their use cases. Remaining read queries, HTTP response projection, streaming/header handling and scenario response availability stay in routes.
- No feature receives a FastAPI Request or application-state object. The existing rating hook-observation fixture patches the new feature owner. `rating/validate.py` is unchanged.
- `rating/cards.py` is 104 lines and `audio/rules.py` is 78. The requested existing email owner is 354 lines after bringing delivery decisions together with its providers and worker handler. This keeps the feature cohesive and avoids a provider split outside this batch; the approximate 300-line guidance is not treated as a hard cap.

## Test-first and focused evidence

Added direct tests before extraction: rating collection failed because `rating.cards` did not exist (`/tmp/task9c-red.log`); email collection failed because `deliver_verification` did not exist (`/tmp/task9c-email-red.log`); the upload fallback test failed because `audio.rules.upload_limits` did not exist (`/tmp/task9c-limits-red.log`). A new test initially used `ApiError.status_code`; correcting it to the existing `ApiError.status` fixed that test assertion. No product workaround was introduced.

Tests use the real local Firestore and Auth emulators, started with the installed Firebase CLI, `api/firebase.json`, project `demo-onolys`, on `127.0.0.1:8080` and `127.0.0.1:9099`. Both test commands below set:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080
FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099
```

Focused command:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/rating api/tests/email api/tests/pipeline/test_first_run.py \
  api/tests/tasks api/tests/test_public_contract.py api/tests/test_contracts_cli.py \
  api/tests/test_isolation.py api/tests/pipeline/test_start_run.py -q --tb=short
```

**492 passed in 181.72s**, `/tmp/task9c-focused.log`. No warning or timing-only failure. Includes racing final submissions and first-run reservations, card canonical storage/limits/no-rating behavior, owner isolation, reset durable enqueue/fallback/replay/idempotency, transient retries/final attempts, auth-email public errors and private logs, and run/report access checks.

Final direct-feature and upload-limit command:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/rating/test_cards.py api/tests/email/test_requests.py \
  api/tests/audio/test_upload_limits.py -q --tb=short
```

**12 passed in 0.58s**, `/tmp/task9c-features-final.log`. This overlaps the focused run; **496 distinct selected cases** have passing evidence. The direct rating test observes committed revision/flags/status from inside the first-run callback and proves a callback failure leaves that final revision committed. Direct email tests cover all verification failure stages and generic/adapter log-field distinctions; ambiguous enqueue returns the original task delivery key. Upload tests cover the existing published values and private fallback logging.

## Structural and generated-contract evidence

- `/tmp/task9c-preservation.py` compares against `cbec53f4`: **14 HTTP model ASTs and all affected route signatures, decorators/router/dependency assignments identical**, `/tmp/task9c-preservation.log`.
- `uv run --no-sync --package onolys-api ruff check api` → **All checks passed!**, `/tmp/task9c-ruff.log`.
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml` → **3 kept, 0 broken**, 357 files/2217 dependencies, `/tmp/task9c-imports.log`.
- `uv run --no-sync --package onolys-api python -m onolys_api.openapi`, `uv run --no-sync --package onolys-api python -m onolys_api.contracts --check`, and `npm --prefix web run gen:api` all exit 0. Logs: `/tmp/task9c-openapi.log`, `/tmp/task9c-contracts.log`, `/tmp/task9c-webgen.log`.
- The preservation script compares bytes using `git show 51dbd64b:<path>`: **23/23 generated artifacts identical** (OpenAPI, 20 public schemas, both TypeScript declarations). Generated-file diff is empty; this batch adds no contract change beyond the earlier R10 text change already present in the checkpoint.
- `git diff --check` passes. Both locally started emulators shut down gracefully after SIGINT, `/tmp/task9c-emulators.log`.

No behavioral deviation, owner-only blocker or timing flake. Tooling/CI migration, remaining Task 9 completion criteria and independent whole-sub-project review stay with the orchestrator's later stages.
