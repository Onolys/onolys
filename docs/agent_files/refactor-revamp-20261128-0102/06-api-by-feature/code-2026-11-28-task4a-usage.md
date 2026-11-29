# Code run — 2026-11-28 — 06 Task 4a: usage and charge handling

Branch: `refactor/revamp`. Started at `019c95fe`; `git pull --ff-only` reported already up to date. Task 3 checkpoint `ba8ee789` reconciles its status/evidence and was fast-forward pushed to the existing branch before this implementation. This scoped implementation stays local; no PR, deploy, branch/worktree creation, live service call or sub-agent. Task 4 remains todo because auth and email are still pending.

## Changes

- Moved `repo/limits.py` into `usage/limits.py` and merged the reservation wrappers, usage view, refusal mapping and UTC calendar functions from `jobs/caps.py`. Per-kind defaults, user overrides (including zero and malformed leaves), daily rather than monthly caps, active-run checks, UTC rollover and HTTP error codes retain their behavior. Usage field/state/refusal constants now live in the existing API `constants.py`.
- Moved `jobs/charging.py` into `usage/charge.py`, together with the Firestore implementations of `reserve_usage`, `release_usage`, `release_run_slot` and the shared in-transaction release. The three entry points accept an explicit `Db`; existing repository methods delegate with their original signatures. Cancel, report publication and stale-run cleanup call the same in-transaction function. The old implementation is removed rather than copied or aliased. The remaining start/interview/session transactions stay with their later feature tasks.
- Preserved reads before writes, vendor retry, counter floors, pinned cap date/fallback, multi-unit refunds, counted/exempt runs, `released`/`unit_kept` idempotency and foreign-session NotFound behavior. Generic data/query/pagination code and all serialized HTTP models are unchanged. Future annotations and a TYPE_CHECKING-only Repo import keep the limits module independent of the runtime repository protocol, preventing a circular import.
- Deleted the three obsolete module paths and updated all source/test imports. Five relevant test files moved into `tests/usage/`; mutation-test selection follows the new paths. Auth and email source/configuration remain unchanged.

## Test-first and corrected fixture

The moved usage-limit test initially failed collection with `ModuleNotFoundError: onolys_api.usage` (exit 2), before the new module existed; its pure limits/cancel-rule selection then passed (44 tests).

The first emulator selection produced **206 passed, 2 failed, 9 deselected in 23.04s**. Both failures came from the existing usage-route seed helper constructing raw usage documents without uid/date, which Task 3's strict owner check rejects with 404. All supported persisted usage writers already set uid/date, as documented by Task 3d. Corrected only this helper's persisted shape; the runtime ownership rule and test assertions remain unchanged. Log: `/tmp/onolys-t4a-focused.log`.

## Final verification

Reused the provided local Firestore emulator at `127.0.0.1:8080`, with the existing fresh demo-project-per-test fixture and real Firestore SDK. No cloud services or credentials were used.

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 uv run --no-sync --package onolys-api pytest \
  api/tests/usage api/tests/test_usage_route.py api/tests/test_cancel_session.py \
  api/tests/test_cancel_route.py api/tests/test_cancel_state.py \
  api/tests/test_cancel_workers.py api/tests/test_cancel_logging.py \
  api/tests/test_run_input_snapshot.py api/tests/test_session_atomicity.py \
  -q -k 'not concurrent and not parallel and not double_release' --tb=short --durations=8
```

**208 passed, 9 deselected in 21.47s**, exit 0. Log: `/tmp/onolys-t4a-focused-final.log`. Covers quota/view/refusal/calendar behavior, counts and refunds, usage HTTP shape/isolation, cancel status/error/logging/worker behavior, malformed pinned-input refunds and atomic publication/slot release.

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 uv run --no-sync --package onolys-api pytest \
  api/tests/test_run.py api/tests/test_start_run.py api/tests/test_retry.py \
  api/tests/test_sweep.py api/tests/test_sweep_fairness.py api/tests/test_cancel_race.py \
  api/tests/test_repo_contract.py \
  -q -k 'not concurrent and not parallel and not contention and not race and not rotate' \
  --tb=short --durations=8
```

**199 passed, 17 deselected in 52.37s**, exit 0. Log: `/tmp/onolys-t4a-integration.log`. Covers run-end release/refund, multi-unit counted/free starts, cap refusals, retry/sweep cleanup and repository contracts including ownership/paging. The `not race` filter also excludes the entire named cancel-race file; no cancel-race outcome is claimed for this command.

Retained real quota/release invariants were then run directly:

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 uv run --no-sync --package onolys-api pytest \
  api/tests/usage/test_caps.py::test_concurrent_reservations_never_exceed_the_cap \
  api/tests/usage/test_caps.py::test_concurrent_attempts_cannot_exceed_the_active_run_limit \
  api/tests/usage/test_charge.py::test_double_release_refunds_once_with_another_run_counted \
  -q --tb=short --durations=5
```

**3 passed in 27.30s**, exit 0. Log: `/tmp/onolys-t4a-races.log`. Six simultaneous day-cap reservations admit exactly three and refuse three (**12.86s**); six active-slot requests admit exactly two and refuse four (**10.11s**); four competing releases refund once while preserving another counted run (**4.23s**). No concurrency test was removed or weakened; no retry policy changed. The previous 335-second broad contention selector was not repeated.

Other checks:

- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **1 kept, 0 broken**, 357 files / 2097 dependencies.
- Full API collection only: **2069/2071 tests collected (2 deselected) in 1.72s**; no import errors. Log: `/tmp/onolys-t4a-collection.log`.
- Both offline generators (`python -m onolys_api.openapi`, `python -m onolys_api.contracts`) succeeded. Exact diff of `api/openapi.json`, `docs/contracts/public` and `web/src/api/schema.d.ts` against T0 `9267a759` is empty; independently checked all **22 Git blob hashes**, exact.
- No imports of `repo.limits`, `jobs.caps` or `jobs.charging` remain. `git diff --check` passed.

## Remaining work

No blocker for this batch. Auth migration and email-rate-limit removal remain Task 4b/c. Task 4 completion, sub-project review, final cleanup/leaf contracts, aggregate coverage, full lanes and hosted under-five-minute timing gates remain pending with the orchestrator. No implementation push or shipping result is claimed.
