---
status: done
summary: Drain periodic voice checkpoint writes before final writes and settle final progress under the current live connection lease.
date: 2026-11-29
---
# Task 10 — Voice reconnect persistence correction

Started from `4a18eb6e`; the independent Task 10c lint/documentation commit `de7aaa59` landed during this scoped correction. This fixes the separate race documented in `code-2026-11-29-task10b-explicit-db.md`.

## Cause and correction

A periodic checkpoint can still write from its database worker thread after cancellation makes the poll coroutine finish. The relay's final disconnect or completion then races that older write. The existing reconnect test reproduced final `duration_s=490` despite `voice_close` elapsed 600; another run lost the disconnect marker. The actual `_io` helper uses `anyio.to_thread.run_sync`; raw asyncio task cancellation leaves its synchronous worker running.

- The poll now retains and shields its checkpoint Task, draining that same Task on cancellation before propagating cancellation. The existing task gather therefore completes before final disconnect/completion writes. Poll interval, timer deadlines and provider handling retain their existing behavior.
- Final `duration_s`, `seen_at` and terminal state now enter the existing settlement transaction together. Optional connection ownership is checked inside that transaction, against a live interview and its current `conn_id`; a stale relay cannot settle a newer connection. Callers without a connection guard and the pre-attachment already-at-cap path preserve their existing behavior.
- Periodic/final checkpoints also require a live interview inside their existing transaction. Matching-lease writes arriving after terminal settlement cannot alter recorded progress. Live matching-lease writes still clear stale disconnect markers.
- Usage release/refund logic is unchanged; it reads the final duration and timestamp from the same settlement data. No schema, timing constant, lock, retry or extra database read was added.

## Red and green evidence

Added three real-Firestore regression cases in `voice/test_relay.py`, keeping the original reconnect test byte-for-byte intact:

1. Hold the synchronous checkpoint at its existing module seam; cancel the poll and verify it remains pending until that writer finishes. Thread events control the adverse ordering; zero-duration event-loop yields deliver cancellation, rather than allowing extra database time.
2. Finish under the current lease, reject a late matching-lease checkpoint against the terminal interview, and preserve final progress on duplicate completion.
3. Finish from an old lease after the interview belongs to a new connection; preserve its live state, duration, timestamp and refund count.

Before the production fix, the exact new selector produced **3 failed, 40 deselected in 1.61s**: poll exited while its writer remained running; a terminal matching-lease write succeeded; stale completion ended the new owner's live interview. `/tmp/voice_checkpoint_red.log`.

After the fix, the same selector produced **3 passed, 40 deselected in 1.40s**. `/tmp/voice_checkpoint_green.log`.

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:$PATH JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 /tmp/fbt/node_modules/.bin/firebase emulators:exec --config api/firebase.json --only firestore,auth --project demo-onolys 'uv run --no-sync --package onolys-api pytest api/tests/voice/test_relay.py -k "cancelled_poll_drains or finish_atomically" -q --tb=short'
```

The impacted gate used both emulators, real Auth/WebSocket connections in the existing relay tests, and the normal real Firestore fixtures throughout:

```sh
PATH=/root/.nvm/versions/node/v22.23.4/bin:$PATH JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 /tmp/fbt/node_modules/.bin/firebase emulators:exec --config api/firebase.json --only firestore,auth --project demo-onolys 'uv run --no-sync --package onolys-api pytest api/tests/voice/test_relay.py api/tests/voice/test_relay_gaps.py api/tests/voice/test_transactions.py api/tests/voice/test_interviews.py api/tests/voice/test_interview_sweep.py -n 2 --dist worksteal -q --tb=short'
```

**124 passed, 62 existing deprecation warnings in 19.24s**, exit 0; `/tmp/voice_checkpoint_impacted.log`. This includes the unchanged reconnect, concurrent takeover, stale-disconnect clearing, owner isolation, refund thresholds, REST settlement, sweep and pre-attach duration-cap behavior.

A fresh emulator pair repeated the exact original `test_reconnect_within_window_resumes_with_elapsed_and_handle` five times with `-n 2 --dist worksteal`; **all five passed**. `/tmp/voice_checkpoint_reconnect_repeat.log`. No reconnect test assertion, threshold, timing, retry, skip or synchronization was changed.

Ruff over `api/src api/tests api/tools` passes. Import-linter passes **4 kept, 0 broken** (including the independently landed leaf contract). Offline `uv run --no-sync --package onolys-api python api/tools/gen_contracts.py` and `--check` pass. `git diff --exit-code 51dbd64b -- api/openapi.json docs/contracts/public web/src/api/schema.d.ts web/src/api/report.d.ts` confirms all 23 contract artifacts remain unchanged. `git diff --check` passes.

## Handoff

This is one scoped correction commit. The orchestrator owns independent review and full Task 10c suite/coverage gates. No full suite, hosted operation, push, PR, deploy or tag was performed here. No owner action or design decision is required for this correction.
