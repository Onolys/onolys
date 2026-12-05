---
status: draft
summary: 8 tasks - queued state and index, run-or-queue start, queueing retry, post-release auto-start with race test, sweep pass, delete manual start, web Waiting UI, docs and dead-code grep
date: 2026-12-05
---
# Tasks: Run queue "Waiting" and auto-start (SP05)
Source of truth: 05-run-queue/PRD.md. Lands after SP04 (rebase on it; consumes its release, charge and reconcile interfaces). Each task test-first, one commit each.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | `queued` state, transitions, waited_ms, index | - | todo |
| 2 | Initial start: run or queue | 1 | todo |
| 3 | Retry queues instead of 429 | 2 | todo |
| 4 | `start_next_queued` after every release (+ race test) | 2, 3 | todo |
| 5 | Sweep `_start_queued` pass | 4 | todo |
| 6 | Delete manual start endpoint and `concurrent` plumbing | 4 | todo |
| 7 | Web: Waiting chip, timeline, progress; delete Start button | 6 | todo |
| 8 | Docs, generated contracts, dead-code grep | 5, 7 | todo |

## Task 1 — queued state, waited_ms, index
What it is / what it means: A new session state `queued` ("Waiting") that never goes stale and can be cancelled or deleted (R1, R6, R9, D2, D5).
What changes at a high level: Add `queued` to `SessionState`, `STATES`, status-doc Literal, `TRANSITIONS` (from `awaiting_input`/`failed`; to `running|cancelled|deleting`), `CANCELLABLE_STATES`, `STATE_PROGRESS=40`, `NEXT_STATE=running`; not in `FAILURES`/`STALE_STATES`. `timing_fields` grows `waited_ms` when leaving `queued` as for `awaiting_input`. Add sessions index `(uid, state, stage_started_at)` to `firestore.indexes.json`.
Done when: state/transition tests pass; `waited_ms` test (awaiting 10s, queued 20s, running => 30s, `started_at` untouched); cancel/delete of `queued` work and sweep does not fail it; Firestore emulator query test proves the index.

## Task 2 — Initial start: run or queue
What it is / what it means: A ready session that cannot start waits as `queued` instead of holding in `awaiting_input` with an error (R2, D3).
What changes at a high level: `start_run` (via `maybe_start_first_run`, callers unchanged) decides in one transaction: slot free and no older queued session of the user => start; else write `queued` (`stage_started_at=now`), return `"queued"`. Held-start error write removed. No charge here.
Done when: test with a running session and a second submit => second `queued`, no error code, no 429; free slot starts directly with no Waiting flash; a new session cannot jump an older queued one; no charge written on queue.

## Task 3 — Retry queues instead of 429
What it is / what it means: Retrying a failed run while busy queues it (R3, D4).
What changes at a high level: `POST /retry` step `run` uses the same path; busy => `failed` to `queued` in one transaction with `retry_count+1` and SP04 `charge_in_transaction`; response `status=queued`, `run_id` null. Run inputs from last run else session. `create_run` stays only as retry's helper for now.
Done when: tests: busy retry returns `queued`, `retry_count`+1, charge once; later queued-to-running start does not increment again; at monthly cap 429 `monthly_cap_reached`, session stays `failed`, nothing written; idle retry still free and unchanged.

## Task 4 — Auto-start after every release
What it is / what it means: Freeing a run slot starts the user's oldest queued session, serialised by the start transaction (R4, D1, FIFO).
What changes at a high level: Add `start_next_queued(db, queue, settings, uid)` loop (oldest queued by `stage_started_at`, `start_run` with `allowed_states=(queued,)`, enqueue run task, stop on queued/none). Call it after commit of run publish, run failure, stale run failure (runner), cancel route, delete handler, enqueue-failure compensation. Enqueue failure fails that session via SP04 refund path, loop continues. `start_with_repair` reconcile triggers on `queued`. Honour configurable `max_active_runs`.
Done when: race test (two queued, two releases committed concurrently on same db): one start per free slot, `active_runs` never above max, no session with two run docs; single release with two queued starts only the oldest; release-path tests for finish, fail, stale-fail, cancel, delete, enqueue-failure compensation; second session reaches `running` with one run doc and a task enqueued after the first reaches `report_ready`.

## Task 5 — Sweep backup pass
What it is / what it means: The 15-min sweep starts queued sessions missed by a crash or by read-path stale settles (R5, D6).
What changes at a high level: `run_sweep` takes `queue`; new `_start_queued` pass over users from the bounded `active_runs` scan plus users with `queued` sessions (oldest first, batch 25) calling `start_next_queued`; `SweepResult.started`; wire `queue` in `app.py`.
Done when: test: release committed, process "crashes" before start, `run_sweep` starts the oldest queued; `started` counted; stale `queued` session untouched; batch bound respected.

## Task 6 — Delete manual start and `concurrent` plumbing (API)
What it is / what it means: Manual start no longer exists (R7, D7; breaking change accepted).
What changes at a high level: Delete `POST /sessions/{id}/runs`, `RunRequest`, `RunStarted`, docstring, `api_docs.py` `startRun`; `create_run` loses manual params/branch; delete `MANUAL_RUN_STATES`, `StartOutcome` `concurrent`/`daily_cap`, `START_OUTCOME`, `HELD_ERROR_CODE`, `CONCURRENT_MESSAGE`, error code `concurrent_runs` (enum, schema, 17 operation descriptions); delete `usage/limits.py` concurrency helpers (`decide_start` etc.) left with no caller (grep-verified). Regenerate `openapi.json` and `docs/contracts/public/`.
Done when: route returns 404/405 (test); `check:api` passes; remaining API tests updated; grep for removed names clean in API.

## Task 7 — Web: Waiting UI, Start button removed
What it is / what it means: Users see "Waiting" and the page needs no click (R8, R6 web, R7 web).
What changes at a high level: Chip `queued: {Waiting, tone wait}`; dashboard poll includes `queued`; timeline run step pending, subLabel "Waiting", line "Waiting for your other session to finish. It starts by itself.", hint "You can leave this page."; `CancelLink`/`isCancellable` include `queued`; `progress.ts` freezes elapsed on `queued`; exhaustive `never` switches. Delete Start button, `run` mutation, `firstStartHeld`/`freeFirstRun`/`needsUsage`, `capReached`, `errors.ts:38`, `reasonForError.ts:56`; regenerate `schema.d.ts`.
Done when: tests: chips, timeline lines, no Start button, dashboard polls while `queued`, `deriveProgress` elapsed excludes wait (30s case), errors/reasonForError tests updated; typecheck compiles; `check:api` passes.

## Task 8 — Docs, generated files, dead-code grep
What it is / what it means: Docs match behaviour; nothing dead remains (acceptance).
What changes at a high level: Update `session-lifecycle` (state table, sweep paragraph), `public-api`, `data-model`, `troubleshooting.md:24`; update e2e fixtures referencing `startRun`; final regeneration.
Done when: grep `concurrent_runs|capReached|MANUAL_RUN_STATES|HELD_ERROR_CODE|START_OUTCOME|CONCURRENT_MESSAGE|startRun|sessions/{id}/runs|RunStarted` empty outside `agent_files`/`node_modules`; `check:api` passes.

Owner-only: none (PRD lists no Manual steps).
