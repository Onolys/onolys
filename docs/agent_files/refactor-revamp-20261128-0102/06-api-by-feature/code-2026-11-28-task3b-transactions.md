# Task 3b — Use Firestore transaction retries

Continued the existing `refactor/revamp` worktree from `1040012dfbb35d5323754829acce56c46510fb1a`; `git pull --ff-only` reported already up to date. Read the project AGENTS, mission, coding rules, and 06 R2/R2a. This is the transaction portion of Task 3 only. No TASKS, public models, CRUD/path reorganization, PR, push, deployment, live provider calls, or new worktree/branch.

## Changes

- Added `data/store.py::in_transaction(client, callback)`, with an explicit Firestore client so email does not acquire an unrelated blob dependency. All 23 existing repository transaction call sites and the email-rate transaction use this implementation. Native `client.transaction(max_attempts=5)` plus `firestore.transactional` owns begin/commit/rollback and its commit attempts; the attempt count lives in API `constants.py`.
- `google.api_core.retry.Retry` owns fresh-transaction retry and all backoff/defaults. Its predicate accepts a direct `Aborted`, or the SDK's exhausted-commit `ValueError` whose direct `__cause__` is `Aborted`. It does not inspect error messages or retry an ordinary application `ValueError`.
- Removed `_contended`, `_retry_txn`, `_uid_lock`, `_is_exhausted`, weak lock tables, the 12-round retry loops, custom jitter, and duplicate email retry code. Email rate-limit business logic stays for Task 4.
- Two nontransaction writes also used the deleted round constant: `update_session` batch commit and `put_idempotency` create. They now use the SDK Retry decorator for direct `Aborted` around their existing vendor write calls, retaining those calls' own default RPC retries. `AlreadyExists` still returns false for idempotency creation.
- Retained quota, claim, API-key, interview, cancellation, release, and cross-instance race invariants. Deleted the lock-table implementation test and the old injected exhaustion tests/case that required retrying a message-shaped `ValueError` without a typed cause; the separately verified synthetic 20-writer lock regression is described below. The unrelated-ValueError guard now calls the shared boundary. New emulator fault tests cover successful commits, rollback, direct read abort with a fresh transaction, native commit retry on the same transaction, and native exhaustion with a fresh transaction; a message identical to native exhaustion still propagates if it has no `Aborted` cause. Four focused unit cases retain repository `GoogleNotFound` mapping and application `ValueError` identity for cancel/release.

## Evidence and the exhausted-commit finding

Installed libraries inspected directly: `google-cloud-firestore 2.34.1`, `google-api-core 2.44.0`. In installed `transaction.py`, only commit `Aborted` receives native retry; line 330 raises `ValueError` from the final `Aborted`. Begin/read exceptions are rolled back and propagate directly.

Baseline command, inside local `firebase emulators:exec --config api/firebase.json --only firestore --project demo-onolys`:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/test_repo_contract.py api/tests/test_firestore_cross_instance.py \
  api/tests/test_email_rate.py -q
```

**113 passed in 19.84s**, exit 0. Log: `/tmp/onolys-t3b-before.log`.

Test-first shared-boundary guard initially failed collection because `onolys_api.data` did not exist. After implementation, the first focused run had 118 passes and one missed sweep call-site failure; that call site was corrected before further validation.

A direct-Aborted-only Retry predicate was insufficient for real invariants. An expanded run produced **5 failures and 178 passes in 161.65s** before being interrupted to address the measured failure. All five failures were native `ValueError` raised from `google.api_core.exceptions.Aborted('409 Transaction lock timeout.')`: eval day-cap, mixed-kind quota, concurrent interview creation, concurrent API-key rotation, and concurrent slot release. This was reported to the parent before changing the approach; the parent explicitly authorized the typed-cause Retry predicate. No meaningful race test was removed or weakened. Log: `/tmp/onolys-t3b-native-only.log`.

The deterministic fault guard then injected five aborted native commits and required the next fresh transaction to succeed: **1 failed, 6 passed in 1.82s** with the original predicate. Failure was exactly native exhausted `ValueError`; log: `/tmp/onolys-t3b-typed-red.log`. The predicate was then extended using only exception types and `__cause__`, with vendor Retry still handling all retry scheduling.

## Removed synthetic lock-pressure assertion

The typed-cause run completed its first **229 tests without a failure**, then remained in `test_caps.py::test_parallel_reserve_burst_under_contention_all_succeed`. At **467 elapsed seconds for the entire pytest process**, the process was terminated (exit 143) without that burst returning a pass or failure; no completed runtime or outcome is claimed for the individual burst. Log: `/tmp/onolys-t3b-with-burst.log`; recorded process timing: `/tmp/onolys-t3b-burst-stop.txt`.

History verified its purpose: `0d2351f58d886f3830f37d09be5d24ec844c93c1` introduced this 20-thread test in the same commit as the per-uid lock table, explicitly describing the test as a regression for serializing same-process callers. It sets both day caps to 100 and the active cap to 1000 and requires every one of 20 simultaneous hot-document writes to succeed; it does not test a quota boundary. Under the parent's explicit authorization and R2a's exception for pathological contention-only tests, removed just this synthetic lock-pressure test and the helper's now-unused worker-count parameter. Six-thread quota tests, the eight-request mixed-kind quota test, all session/key/release invariants, and all cross-instance tests remain unchanged. Runtime retry policy was not tuned for the test. The final focused selection was rerun after this test-only removal.

## Operational limits

The emulator exposes pessimistic lock timeouts under concurrent writes to hot quota/session/key documents, and native commit attempts can exhaust even for six local callers. Multiple Cloud Run instances can contend on the same documents too. Retry remains bounded by google-api-core's default 120-second retry timeout (initial backoff 1 second, maximum 60, multiplier 2); an individual in-flight RPC may extend wall time beyond that retry budget. This change adds no local serialization, custom rounds, sleeps, or contention guarantees beyond the vendor policies.

## Final verification

Final focused command, inside the same local Firestore-only demo emulator:

```bash
uv run --no-sync --package onolys-api pytest \
  api/tests/data/test_store.py api/tests/test_repo_contract.py \
  api/tests/test_firestore_cross_instance.py api/tests/test_email_rate.py \
  api/tests/test_firestore_client.py api/tests/test_session_atomicity.py \
  api/tests/test_cancel_race.py api/tests/test_start_run.py \
  api/tests/test_first_run.py api/tests/test_caps.py \
  api/tests/test_daily_only_caps.py api/tests/test_sweep.py \
  api/tests/test_sweep_fairness.py api/tests/test_interview_link.py \
  api/tests/test_interview_sweep.py api/tests/test_retry.py \
  api/tests/repo/test_transaction_errors.py -q --durations=15
```

**356 passed in 335.30s (0:05:35)**, exit 0; local Firestore emulator stopped normally. Log: `/tmp/onolys-t3b-final.log`. This includes the required repository contract, cross-instance, email-rate, all new fault/error-mapping tests, six-thread quota and mixed-kind quota invariants, session atomicity/cancel/start/retry, repeated first-run races, and sweep/interview lifecycle checks.

Highlighted retained test timings (all passed):

- Mixed-kind quota boundary, eight requests/six workers: **52.84s**.
- Repeated HTTP first-run race across all input orders: **33.40s**.
- Six-thread eval day-cap boundary: **15.12s**.
- Concurrent reservation cap invariant: **13.03s**.
- Concurrent slot release: **11.27s**.
- Concurrent interview reservation: **11.09s**.
- Concurrent API-key rotation: **10.80s**.

Other checks:

- `uv sync --frozen --package onolys-api`: exit 0, 114 packages checked.
- `uv run --no-sync --package onolys-api pytest api/tests/repo/test_transaction_errors.py api/tests/test_firestore_client.py api/tests/test_repo_uid_filter.py -q`: **11 passed in 0.23s**.
- `uv run --no-sync --package onolys-api ruff check api`: **All checks passed!**
- From `api/`, `uv run --no-sync --package onolys-api lint-imports pyproject.toml`: **1 kept, 0 broken**, 355 files / 2071 dependencies.
- Both contract generators (`python -m onolys_api.openapi` and `python -m onolys_api.contracts`) succeeded; `git diff 9267a759 --exit-code -- api/openapi.json docs/contracts/public web/src/api/schema.d.ts` is empty. Independently hashed all **22 working public-contract files**, exact against T0 `9267a759`.
- `git diff --check`: exit 0. No removed retry/lock symbols or custom jitter remain in the repository/email transaction paths.

No blockers remain for this batch. Remaining data/paths/models/CRUD work, Task 3 status tracking, sub-project review, aggregate coverage, hosted CI, and shipping remain with the parent orchestrator; none is claimed complete here.
