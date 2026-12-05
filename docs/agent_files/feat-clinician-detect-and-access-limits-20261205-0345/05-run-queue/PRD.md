---
status: draft
summary: New `queued` ("Waiting") state replaces the 429/Start-button hold; every run release auto-starts the user's oldest queued session via one start transaction; POST /sessions/{id}/runs and its web/dead code are deleted
date: 2026-12-05
---
# PRD: Run queue "Waiting" and auto-start (SP05)

**Repo/branch:** onolys, `feat/clinician-detect-and-access-limits` (PR 5 of 8, Phase 2)
**Depends on:** SP04 (lands first; same files). Brief `../brainstorm.md` decisions #15, #21-#23, #25 locked.
**Owns:**
- API: `pipeline/{start,reservations}.py`, `routes/{runs,sessions}.py`, `sessions/{sweep,lifecycle,deletion,state}.py`, `tasks/runner.py`, `app.py` (sweep wiring), `utils/{constants,api_docs}.py`, `usage/limits.py` (dead concurrency helpers only).
- Web: `features/dashboard/chips.ts`, `features/session/{timeline,progress,CancelLink,SessionPage}.tsx|ts`, `api/errors.ts`, `app/analytics/reasonForError.ts`.
- Infra/data: `onolys/firebase/firestore.indexes.json`. Generated: `openapi.json`, `docs/contracts/public/`, `web/src/api/schema.d.ts`.
- Docs: `docs/onolys/{concepts/session-lifecycle,reference/public-api,reference/data-model}.md`, `docs/troubleshooting.md:24`.
- **Shared with SP04** (rebase on it): `pipeline/{reservations,start,run}.py`, `sessions/sweep.py`, `SessionPage.tsx`, `timeline.ts`, `api/errors.ts`. **Shared with SP07:** `pipeline/start.py` (`maybe_start_first_run` caller), `timeline.ts`, `SessionPage.tsx`.

## TL;DR
One active run per user stays (`MAX_ACTIVE_RUNS=1`). A ready session that cannot start becomes `queued` ("Waiting") instead of sitting in `awaiting_input` with a Start button. Whenever a run slot is freed, the user's oldest queued session is started by the same `start_run` transaction that already guards the slot, so two racing releases cannot double-start. The 15-min sweep is the backup. Manual start is deleted.

## Problem
A held first run stays `awaiting_input` with error `concurrent_runs` and needs a click `[verified: timeline.ts:152, SessionPage.tsx:256]`. Retries that hit the limit get 429 `concurrent_runs` `[verified: start.py create_run]`. Users stall waiting for a button.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| `queued` state, "Waiting" chip + timeline line | Raising the per-user run limit |
| Auto-start on every release; FIFO per user | Cross-user fairness / global queue |
| Retry queues instead of 429 | Changing the retry cap (3) or retry-is-free rule |
| Delete manual start + `concurrent` plumbing | Re-run in product (stays eval-only) |

## Requirements
**R1 State.** `queued` added to `SessionState`, `STATES`, status-doc Literal, `TRANSITIONS`: `awaiting_input` and `failed` to `queued`; `queued` to `running | cancelled | deleting`. Not in `FAILURES`/`STALE_STATES` (never stale-failed). Added to `CANCELLABLE_STATES`; `STATE_PROGRESS[queued]=40` (stays at the awaiting bar), `NEXT_STATE[queued]=running`.
**R2 Initial start.** `maybe_start_first_run` (unchanged callers: rating submit, transcribe handler, `persist_transcript`; SP07 adds its own) runs `start_run`. When ready (transcript, clinician, rating) but `active_runs >= max_active` OR an older queued session of the user exists, the same transaction writes `state=queued` (stage_started_at=now) and returns `"queued"`. Otherwise it starts. Never a charge here (SP04 charged at submit).
**R3 Retry.** `POST /retry` for step `run` goes through the same path; busy, it moves `failed` to `queued` in one transaction, counts `retry_count+1` and (SP04 R6) calls `charge_in_transaction` (429 `monthly_cap_reached` still possible, nothing written). Response `status` becomes `queued`, `run_id` null. The later queued-to-running start does not count a retry again. Run inputs (preset, n_runs, span) come from the last run when one exists, else the session.
**R4 Auto-start.** `start_next_queued(db, queue, settings, uid)` = loop: read oldest `queued` (`uid`, `state`, `stage_started_at` asc, limit 1), call `start_run` (policy `allowed_states=(queued,)`), enqueue the run task; stop on `queued`/none. Called after the commit of every release: run publish, run failure, stale run failure (all in the run task runner after the handler returns), cancel route, delete handler, enqueue-failure compensation. Enqueue failure fails that session through the normal path (SP04 refund hook), then the loop continues.
**R5 Sweep.** `run_sweep` gains `queue`; a new `_start_queued` pass takes users from the bounded `active_runs`-scan plus users with queued sessions (`state=="queued"` scan, oldest first, batch 25) and calls `start_next_queued`. Covers a crash between release commit and start, and stale-settle on read paths (no queue there). `SweepResult` gains `started`.
**R6 waited_ms.** `timing_fields` adds the time spent when leaving `queued` exactly as for `awaiting_input` (`prev_state in (awaiting_input, queued)`). Today it grows only when `awaiting_input` is left `[verified: state.py:259]`; `started_at` untouched. Web `progress.ts` treats `queued` as frozen like `awaiting_input` (elapsed stops at wait start; `waited_ms` excludes it afterwards).
**R7 Deletions.** `POST /sessions/{id}/runs` (`start_run` route, `RunRequest`, `RunStarted`, route docstring, `api_docs.py` `startRun`) `[verified: grep RunStarted\|RunRequest → only routes/runs.py (+ unrelated engine RunRequest)]`; `create_run` loses `n_runs/preset/coded_span/override_coded_span/presets` params and the manual branch (retry is its only caller `[verified: grep create_run → start.py, routes/runs.py]`); `MANUAL_RUN_STATES`; `StartOutcome` `concurrent`/`daily_cap`, `START_OUTCOME`, `HELD_ERROR_CODE`, `CONCURRENT_MESSAGE`; error code `concurrent_runs` (openapi enum, `docs/contracts/public/errors/public-error-response.schema.json:77`, descriptions in 17 operations); `start_with_repair` keeps reconcile but triggers on `queued`; the held-start error write in `start_run`. Web: Start button + `run` mutation + `firstStartHeld`/`freeFirstRun`/`needsUsage` leftovers (`SessionPage.tsx:74-90,103,256-265`), `capReached` (`timeline.ts:25,152-159,192`), `errors.ts:38`, `reasonForError.ts:56`. Dead-code grep run at the end (see Acceptance). Nothing else calls the endpoint: eval's `/v1/runs` is a separate API `[verified: grep startRun eval → eval's own function]`; only web `SessionPage.tsx`, e2e fixtures, tests, docs and generated files reference it.
**R8 Web.** Chip `queued: {text:"Waiting", tone:"wait"}`; dashboard poll interval also includes `queued`. Timeline: run step pending with subLabel "Waiting"; line "Waiting for your other session to finish. It starts by itself."; hint "You can leave this page." Cancel available (`CancelLink` set + `isCancellable`). Switch default `never` forces exhaustive handling.
**R9 Index.** `onolys/firebase/firestore.indexes.json`: add sessions `(uid ASC, state ASC, stage_started_at ASC)` COLLECTION; sweep scan reuses existing `(state, stage_started_at)` `[verified: firestore.indexes.json]`.

## Architecture
```
start_run txn (first run | retry | from queued) -- reads: session, user(active_runs), oldest queued of uid, usage if retry-charge
  slot free and (no older queued or I am it) -> run doc, running, active_runs+1     => enqueue run task
  else (first run | retry)                    -> state=queued (retry: +charge, +retry_count) => "queued"
release (finish|fail|cancel|delete|stale|compensate): unchanged txn, active_runs-1   (SP04)
  after commit -> start_next_queued(uid) -> start_run(queued policy)  (+ sweep every 15 min)
```
- **Why no handoff inside the release txn:** run-task enqueue cannot be inside a Firestore transaction. Releasing and starting as two committed steps is safe because `start_run` re-reads `active_runs` and the session state in its own txn: two racers contend on the user doc, Firestore aborts one, it sees `active_runs=1` and returns `queued`. A crash between them leaves a queued session with a free slot; the sweep starts it.
- FIFO: the `start_run` queue check prevents a new session jumping the slot that a release just freed.
- Queue order key is `stage_started_at` (set when entering `queued`), so no new field; a retried session queues behind earlier waiters.
- SP04 untouched interfaces consumed: `release_run_slot`/`release_run_in_transaction`, `charge_in_transaction`, `reconcile_active_runs`.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| D1 | Handoff | Post-commit `start_next_queued` re-running `start_run` | Promote inside the release txn | Enqueue cannot be transactional; start txn already serialises on `active_runs` |
| D2 | Order key | `stage_started_at` + new composite index | New `queued_at` field | Field already maintained on every transition |
| D3 | Hold on non-busy first run | One txn decides run-or-queue | Always queue, then promote | No Waiting flash for the normal case |
| D4 | Retry counting | Count at `failed` to `queued` | Count at later start | Matches "counted when the state changes" |
| D5 | Stale/queued | `queued` never stale-failed | Add to `STALE_STATES` | Wait is bounded by the other run, which has its own stale rule |
| D6 | Sweep | Extra queued pass in existing 15-min sweep | New scheduler job | No new infra |
| D7 | Endpoint | Delete, no deprecation | Keep as no-op | Breaking changes accepted |

## Risks / Open Questions
- [OPEN] Post-04 `usage/limits.py` may still hold `decide_start`/concurrency helpers; delete whatever has no caller after R7 (grep at implementation).
- [OPEN] Stale settle on read paths (`list_sessions`, `get_session`) has no queue; a run failed there frees a slot but the queued session waits for the sweep (<=15 min). Default: accept; alternative is plumbing `queue` into read routes.
- [OPEN] `max_active_runs` is configurable (`utils/config.py:79`, default 1); loop starts as many queued sessions as slots allow.
- [RESOLVED: double start] Serialised by the user-doc read-modify-write in `start_run`.
- [RESOLVED: cancel while queued] No run exists; no slot or charge change (SP04: cancel never refunds).
- [DEFERRED] Showing a queue position.

## Acceptance Criteria
- Dead-code grep returns nothing outside `agent_files`/`node_modules`: `concurrent_runs|capReached|MANUAL_RUN_STATES|HELD_ERROR_CODE|START_OUTCOME|CONCURRENT_MESSAGE|startRun|sessions/{id}/runs|RunStarted`; `check:api` passes after regeneration; `POST /sessions/{id}/runs` is 404/405.
- Test: user with a running session submits a second; it becomes `queued` (no error code, no 429); when the first reaches `report_ready` it is `running` with one run doc and a run task enqueued.
- Race test: two sessions queued, two releases committed concurrently (two threads/repos on the same db): exactly one starts per free slot, `active_runs` never exceeds max, no session has two run docs; a single release with two queued starts only the oldest.
- Release-path tests: each of finish, fail, stale-fail, cancel, delete, enqueue-failure compensation starts the oldest queued session; crash between release and start, then `run_sweep` starts it.
- Retry: busy retry returns `status=queued`, `retry_count`+1, charge applied once; later start does not increment again; at monthly cap 429 and the session stays `failed`; free retry when idle unchanged.
- `waited_ms` test: awaiting 10s, queued 20s, then running: `waited_ms`=30s; web `deriveProgress` elapsed excludes it.
- Cancel/delete of a `queued` session work; a `queued` session is not failed by the sweep.
- Web: chip "Waiting", timeline line, no Start button, dashboard polls while `queued`; timeline/chips/errors tests updated; exhaustive `never` switch compiles.
- Firestore emulator query test for the new index; docs updated (`session-lifecycle` state table + sweep paragraph, `public-api`, `data-model`, `troubleshooting.md:24`).
