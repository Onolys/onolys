# Code run — 2026-11-28 — 06 Task 6b session lifecycle transactions

Branch/worktree: `refactor/revamp`, `/root/projects/onolys/onolys/.worktrees/refactor/revamp`.
Starting checkpoint: `245ed379` (Task 6a); `git pull --ff-only` was already current.
Commit message: `06-api-by-feature: Task 6b — Move session lifecycle transactions into the feature`.

Read AGENTS, mission, coding rules, 06 PRD R1/R2/Task 6 and the Task 6a artifact. Used the delegated dev-code task method. No branches, worktrees, PRs, deployment, push, sub-agents, live-provider calls or TASKS edits.

## Implemented

- `sessions/lifecycle.py` owns `transition_session`, `confirm_speaker`, `cancel_session`, `publish_report`, their exclusive helpers and the former `jobs/alive.py` blob-write guard. Transactions take explicit `Db` and call shared native `in_transaction`; ownership uses shared `owned` inside the transaction. Existing repository methods are thin delegates for current callers, as required until final cutover.
- `sessions/sweep.py` owns `fail_stale_session` and `reconcile_active_runs`. The existing bounded stale-query and persisted active-user cursor code moved cohesively into `sessions/sweep_scan.py`; repository delegates and the direct fairness test now target that module. Active cursor ordering, name tie-break, projection, wrap, checkpoint writes, stale-time checks and run-release accounting are preserved.
- `sessions/deletion.py` replaces `jobs/delete.py`, owns failed-upload discard and tombstone cleanup, and now owns the audio-prefix cleanup formerly nested in audio validation. Validation still translates a cancel conflict to `Cancelled` and purges only after the discard transaction succeeds.
- Report version allocation, unique large-report blob keys, duplicate-publish cleanup, cancellation/deletion/completion guards, atomic child writes, pure transition-plan timing, run cap/refund release and cancellation logging retain their existing behavior. No new shared data or queue implementation was introduced.
- Tightened the missing status-mirror owner checks: publish, speaker confirmation, cancel, stale failure and upload discard now refuse an existing foreign-owned mirror before writing. Existing absent-mirror behavior stays unchanged: transition/publication require it; the other writers can create it. The new emulator regression checks all six writers, including large-report blob cleanup on refusal.
- Repointed source imports, app lifecycle injection, transcription test injection and the transaction-boundary monkeypatch. Transcription's external injected-hook signatures are unchanged, and import-linter continues to forbid sessions imports from transcription. Both obsolete jobs modules are deleted; no old import shim remains.
- Regrouped deletion, cancellation state/transaction/race, blob-write guard and session atomicity tests under `tests/sessions/`. HTTP route transformations remain in place for Task 6c; their helper imports follow the moved tests.

## Test-first evidence

Repointing the existing cancellation-worker test before moving the guard failed collection with `ModuleNotFoundError: No module named 'onolys_api.sessions.alive'`, `/tmp/task6b-red.log`. The guard was subsequently consolidated into lifecycle with all imports repointed again.

Before adding mirror ownership checks, the new emulator regression reported **5 failed, 1 passed**, each failure `DID NOT RAISE NotFoundError` for the unsafe writers, `/tmp/task6b-owner-red.log`. After the checks, the six cases plus transaction error mapping passed **10 tests in 0.69s**, `/tmp/task6b-owner-green.log`.

## Verification

Started both real local Firebase emulators using existing tooling:

```bash
/tmp/fbt/node_modules/.bin/firebase emulators:start --config api/firebase.json \
  --only firestore,auth --project demo-onolys
```

All behavior gates used `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` and `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099`.

Focused initial lifecycle/cancel/delete/stale/artifact/data gate:

```bash
uv run --no-sync --package onolys-api pytest api/tests/sessions \
  api/tests/repo/test_transaction_errors.py api/tests/test_cancel_logging.py \
  api/tests/test_cancel_route.py api/tests/test_run_artifacts.py \
  api/tests/audio/test_upload_failure.py api/tests/test_repo_contract.py \
  api/tests/test_repo_uid_filter.py -q --tb=short
```

**313 passed in 91.60s**, `/tmp/task6b-focused.log`.

Final transaction/stale/sweep and cross-instance concurrency gate, after lifecycle consolidation and shared-owner-helper cleanup:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/sessions/test_lifecycle.py api/tests/sessions/test_atomicity.py \
  api/tests/sessions/test_stale.py api/tests/sessions/test_sweep.py \
  api/tests/sessions/test_sweep_fairness.py api/tests/sessions/test_cancel_session.py \
  api/tests/repo/test_transaction_errors.py api/tests/test_firestore_cross_instance.py \
  -q --tb=short
```

**84 passed in 16.43s**, `/tmp/task6b-concurrency-final.log`. Includes cross-instance transition-vs-cancel, publish-after-cancel, discard unlink, stale/reconcile repair and concurrent claim/reservation/idempotency smoke; atomic report/run/session/release, large-transcript loser cleanup, and exclusive child-plan writes are retained.

Post-consolidation guard/delete/artifact/failed-upload/validation gate:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/sessions/test_alive.py api/tests/sessions/test_deletion.py \
  api/tests/test_run_artifacts.py api/tests/audio/test_upload_failure.py \
  api/tests/audio/test_validate.py -q --tb=short
```

**72 passed in 25.02s**, `/tmp/task6b-cleanup-final.log`.

- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**, `/tmp/task6b-ruff-final.log`.
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **2 kept, 0 broken** (348 files, 2086 dependencies), `/tmp/task6b-imports-final.log`.
- Whole API collection only: **1974/1976 collected, 2 deselected**, no errors, 0.80s, `/tmp/task6b-collection-final.log`.
- Both offline generators succeeded: `uv run --no-sync --package onolys-api python -m onolys_api.openapi` and the same prefix with `python -m onolys_api.contracts`.
- All **23** generated files are byte-exact against `51dbd64b`: OpenAPI, 20 public schemas, `web/src/api/schema.d.ts` and `web/src/api/report.d.ts`. `/tmp/task6b-contracts.log` reports zero differences; generated files remain unchanged.
- Obsolete module-reference grep and `git diff --check` pass. No unrelated slow full test lane was repeated.

## Intentional layout exceptions and remainder

New/changed session sources are within the approximate 300-line guidance: lifecycle 280, deletion 133, sweep 282, sweep_scan 67; state remains 274. `deletion.py` keeps destructive cleanup readable and `sweep_scan.py` keeps bounded candidate/cursor queries together rather than growing sweep beyond 300 lines. These are the two intentional additions to the PRD's three-file sketch.

Task 6c still owns HTTP session business transformations and remaining session route/test regrouping. Repository delegates are intentionally retained until final cutover; other feature transactions and repository retirement remain their later tasks. No blockers or owner-only actions were found. Independent sub-project review, aggregate coverage, hosted CI and shipping remain the orchestrator's later gates; no completion claim is made for them.
