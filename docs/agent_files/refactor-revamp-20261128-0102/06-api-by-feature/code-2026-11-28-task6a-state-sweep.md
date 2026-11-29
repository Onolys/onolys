# Code run — 2026-11-28 — 06 Task 6a session state and stale sweeps

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting implementation checkpoint: `1453da581fb0d118251a32ad5161937b51f3dde6`.
Commit message: `06-api-by-feature: Task 6a — Group session state and stale sweeps`.

## Checkpoint and scope

`git pull --ff-only` was already current. Task 5 completion was reconciled in `TASKS.md` with audio `c6229a3c98993877050a7cad9b202533df3a973f` and transcription `cb194098f55c462200122492b98ab6bae2d0edbb`. Documentation checkpoint `1453da58` was fast-forward pushed to the existing branch; `git ls-remote` independently matched it. The ignored handoff was updated. Chirp remains separately cohesive, explicit lifecycle hooks preserve the transcription leaf, and Task 5's exact-contract evidence is linked there.

Applied the task-agent dev-code method after reading AGENTS, mission, coding rules, 06 PRD R1/R2/R3 and Task 6. No new branch/worktree, sub-agent, PR, deployment, tag, force push or live-provider call. This Task 6a implementation is local only. Task 6 remains `todo` until its remaining batches are complete.

## Implemented

- Merged `jobs/machine.py` and root `progress.py` behavior into `sessions/state.py` (274 lines), including the unchanged transition checks, atomic plan construction, progress weights, expected-duration interpolation hints and timing behavior. Extracting policy tables made a separate progress source file unnecessary.
- Combined `jobs/stale.py`, `jobs/sweep.py` and the active cursor helper formerly in `repo/scans.py` in `sessions/sweep.py` (229 lines). Updated all callers, module monkeypatches and relevant docstrings; no old import shim remains.
- Centralized session Literal aliases/state names, allowed transitions/status fields, progress/duration tables, sweep/stale limits and shared worker attempt/deadline/lease/upload-URL values in the existing `constants.py`. `SessionState` remains an actual `Literal`; named values derive from its arguments, so schema semantics and one source of state names are preserved. Existing cancellation policy uses those names with identical values.
- Moved the stale-session candidate query out of `data/docs.py` and the persisted active-user scan transaction out of `FirestoreRepo`. Both authorized cross-user scans use `query_unowned` in `sessions/sweep.py`. The generic query helper now accepts the vendor transaction and forwards it to the same query implementation. Existing repository methods delegate to these feature-owned scan functions while the repository facade is retired in later tasks.
- Preserved the checkpoint's `(active_runs, uid)` sort key, name tie-break, wrap after the last candidate, malformed-checkpoint restart, bounded result pages, deletion grace/back-of-queue behavior, stale recheck races and idempotency. The active-user scan projects only `active_runs`, retaining the old raw scan's ability to ignore unrelated malformed account metadata; one emulator regression covers this explicitly.
- Moved the five state/progress/stale/sweep/fairness behavior test files into `tests/sessions/`. Existing sweep races, stale-state and cancellation/slot-release assertions are retained. Extended the existing transcription import-linter contract from the former machine module to all existing `sessions/` modules.

## Test-first evidence

Before creating the feature package, repointed the existing state behavior test to its intended module:

```bash
uv run --no-sync --package onolys-api pytest api/tests/test_machine.py -q --tb=short
```

It failed collection with `ModuleNotFoundError: No module named 'onolys_api.sessions'` (one collection error in 0.22s), `/tmp/task6a-red.log`.

## Verification

Started the existing dual-emulator CLI with Node 22 on PATH:

```bash
/tmp/fbt/node_modules/.bin/firebase emulators:start --config api/firebase.json \
  --only firestore,auth --project demo-onolys
```

The behavior gates below use `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` and `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`:

```bash
uv run --no-sync --package onolys-api pytest api/tests/sessions \
  api/tests/test_failure_kind.py api/tests/test_cancel_state.py \
  api/tests/test_session_atomicity.py api/tests/test_worker.py \
  api/tests/test_repo_contract.py api/tests/test_repo_uid_filter.py \
  api/tests/test_t08_hardening.py -q --tb=short
```

**278 passed in 59.44s**, `/tmp/task6a-focused-final.log`. Includes worker task endpoints, bounded/idempotent sweep endpoint, cross-instance fairness, stale/finish and stale/run-slot behavior, atomic plans and owner isolation. The first pass caught two stale test references (a nonexistent path helper in the new regression, and `_NOT_DELETING` after centralization); both were corrected before the final green pass.

After combining progress into `sessions/state.py`, reran all `api/tests/sessions`: **91 passed in 7.18s**, `/tmp/task6a-session-final.log`.

Additional app, first-run, retry, run, cancellation and durability gate:

```bash
uv run --no-sync --package onolys-api pytest api/tests/test_sessions.py \
  api/tests/test_sessions_integration.py api/tests/test_first_run.py \
  api/tests/test_retry.py api/tests/test_run.py api/tests/test_cancel_workers.py \
  api/tests/test_real_flow.py api/tests/test_combined_integration.py \
  api/tests/test_t10_durability.py -q --tb=short
```

**204 passed, 4 warnings in 180.84s (3m00s)**, `/tmp/task6a-app-final.log`. Warnings are the existing dependency websocket deprecations. The selected tests include the retained concurrent first-run/retry invariant and real combined stub-to-report flow.

Final pure state/progress and schema CLI selection (without emulator variables):

```bash
uv run --no-sync --package onolys-api pytest api/tests/sessions/test_state.py \
  api/tests/sessions/test_progress.py api/tests/test_openapi.py \
  api/tests/test_contracts_cli.py api/tests/test_public_contract.py \
  -m 'not firestore and not live and not flaky and not nightly' -q --tb=short
```

**38 passed, 37 deselected in 1.81s**, `/tmp/task6a-unit-final.log`. After reusing named states in cancellation policy, the pure cancellation/state/progress selection passed **40 tests, 28 deselected in 0.07s**, `/tmp/task6a-policy-final.log`.

- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **2 kept, 0 broken** (346 files, 2054 dependencies), `/tmp/task6a-imports-final.log`.
- Whole API collection: **1968/1970 collected, 2 deselected**, no errors (1.10s), `/tmp/task6a-collection-final.log`.
- Both offline generators succeed (`python -m onolys_api.openapi` and `python -m onolys_api.contracts` with the same uv prefix); all **23** generated OpenAPI/public-schema/web-declaration files are byte-exact against `51dbd64b`. Generated files are unchanged.
- Old-module import grep, `git diff --check` and staged whitespace checks are clean.

## Exact remainder

Three closely related data transactions deliberately stay in `repo/firestore.py` for Task 6b: `transition_session`, `fail_stale_session` and `reconcile_active_runs`. Their existing atomic ownership checks, fresh-state guards and shared usage release remain untouched; this batch moves only their state/progress callers and the bounded scan transaction.

The rest of Task 6 still owns session cancellation/publication/speaker-confirmation/discard transactions, `jobs/alive.py`, `jobs/delete.py`, lifecycle business logic in public session routes and the associated remaining tests. No public cancel/publish/confirm/delete flow is redesigned in this batch. Repository facade/proxy retirement and final leaf enforcement remain later work. Full-suite/aggregate coverage, hosted CI timing and independent sub-project review remain pending; no such completion claim is made here.
