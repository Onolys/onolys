---
status: draft
summary: Delete concurrency counter, session retry and manual start; add the Usage class and slots module, migrate session and interview call sites, delete usage/charge.py, document in usage.md
date: 2026-12-09
---
# Tasks: Usage module (SP09)
Source of truth: `09-usage-module/PRD.md`. Removes the concurrency counter, user-facing session retry and manual start (API, web, contracts, docs), then centralises every usage-doc read/write and the refund rule in `usage/allowance.py`, and migrates uploads and interviews onto it. SP05 (run queue) is scrapped; its still-needed deletions are tasks 1-3. Existing CI (`.github/workflows/prod-ci.yml`) already runs API and web tests; no CI task needed. Tests are written first in every task; locally run only typecheck and lint (no emulator-backed or full test runs, per `docs/rules/infra-rules.md` rule 2); push and let CI run the tests, and read its results.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Remove concurrency counter from the API | none | todo |
| 2 | Remove session retry from the API | 1 | todo |
| 3 | Remove manual start (`POST /runs`) from the API | 2 | todo |
| 4 | Web removals; regenerate OpenAPI and public contracts | 1, 2, 3 | todo |
| 5 | `Usage` class and `usage/slots.py` | 1 | todo |
| 6 | Migrate session call sites; delete `usage/charge.py` | 3, 5 | todo |
| 7 | Migrate interviews to `Usage` and slots | 5, 6 | todo |
| 8 | Docs: `concepts/usage.md`, concurrency/retry/manual-start removal | 4, 6, 7 | todo |

## Task 1 — Remove concurrency counter from the API
What it is / what it means: R4, D8. A user may have any number of runs in flight; the second lifecycle (take/release slot) goes away.
What changes at a high level: delete `active_runs`/`max_active_runs` user fields and `Settings.max_active_runs` (and `.env.example`), `decide_start`/`_at_active_limit`, the run `released` flag, `release_run_slot`/`release_run_in_transaction` and all callers, `reconcile_active_runs`, `list_uids_with_active_runs`, the sweep active-runs scan and `ACTIVE_SCAN_ID`, `start_with_repair`'s concurrent branch, the `"concurrent"` outcome, `HELD_ERROR_CODE`, `CONCURRENT_MESSAGE`, error code `concurrent_runs`, and the held-first-run error write. `_compensate` only marks the run failed. Stored values stay inert (D16).
Done when: concurrency-only tests are deleted and the rest updated (test_start_run, test_run, test_first_run, test_sweep, test_sweep_fairness, test_cancel_session, test_deletion, test_limits, test_errors, test_paths pass); API typecheck and lint clean; grep for the PRD's concurrency names finds nothing in API src.

## Task 2 — Remove session retry from the API
What it is / what it means: R10, D13. A failed session is terminal; the user uploads again (new submit, new unit). No restart after refund.
What changes at a high level: delete `POST /sessions/{id}/retry`, `RetryStarted`, `retries_left` on session detail, `retry_session`, `retry_step`, the retry branch/`retry_max` of `create_run`/`start_run`/`StartPolicy`, the re-charge at retry, `retry_allowed`, `SessionDoc.retry_count` reads, `TaskPayload.retry` and the `-r{n}` task-name suffix (handlers, validate, transcribe), `MAX_SESSION_RETRIES`, `RETRY_STEP_STATES`, the retrySession api_docs entry. Keep worker redelivery, `RetryableError`, `RETRYABLE_CODES`, `RETRY_SLACK_S`, `upload_retry`. Stored `retry_count` stays inert.
Done when: `pipeline/test_retry.py` and `test_retry_dispatch.py` deleted; test_reservations, test_run_input_snapshot, test_first_run, test_isolation, test_public_contract and any `retry_count`/`retries_left` assertions updated and passing; typecheck and lint clean; PRD retry grep clean in API src.

## Task 3 — Remove manual start (`POST /runs`) from the API
What it is / what it means: R11, D14. First run always auto-starts via the first-run policy; charge is once at submit.
What changes at a high level: delete the `POST /sessions/{id}/runs` route, `RunStarted`, `RunRequest` (API only), the manual-policy branch of `start_run`, the manual path and `first_run_held` in `create_run` (collapse into the single first-run start if natural), `MANUAL_RUN_STATES`, the startRun api_docs entry. `GET /sessions/{id}/runs` and `GET /runs/{run_id}` stay; engine `RunRequest` and eval untouched.
Done when: test_create_run, test_start_run, test_first_run, test_run_input_snapshot, routes/test_runs, test_isolation, test_public_bodies_forbid, test_acceptance_flow, test_service_modes, test_cancel_session, test_failure_kind updated and passing; typecheck and lint clean; PRD manual-start grep clean in API src.

## Task 4 — Web removals; regenerate OpenAPI and public contracts
What it is / what it means: R4, R10, R11 web and contract parts.
What changes at a high level: web drops `concurrent_runs` copy/mapping and its analytics reason, the Start button and run mutation, the held-start state in `timeline.ts`, `RetryButton`, the retry mutation/countdown/`retriesLeft` in `SessionPage`, `FailureAction "retry"` (failed offers new session / upload different only), `retries_left` in status listener and `useSessionStatus`, `RETRY_COUNTDOWN_S`, `coding_retry`, e2e `retryFailedRun`. Regenerate `openapi.json`, `docs/contracts/public` (via `gen_contracts.py`, never by hand: CI checks the diff) and `schema.d.ts`; drop `RunRequest`/`RunStarted` from `gen_contracts.py` so their schemas disappear. `freeRun`/`free_run` stays (used by the cancel dialog). Follow `docs/rules/analytics-rules.md`: removing `coding_retry` and the `concurrent_runs` reason updates `events.ts`, `reasonsByCode` and their tests (rules 13, 14).
Done when: `RetryButton.test.tsx` deleted; errors.test, reasonForError.test, SessionPage.test, timeline.test updated and passing; e2e journeys updated; web typecheck and lint clean; OpenAPI has no `/retry`, POST `/runs` or `concurrent_runs`; PRD retry, manual-start and concurrency greps clean across web and contracts.

## Task 5 — `Usage` class and `usage/slots.py`
What it is / what it means: R1, R2, R3, D1, D2, D4, D5, D6, D9. New module, not yet wired in.
What changes at a high level: add `usage/allowance.py` with `charge_counted`, `refund_applies` (by `KIND_BY_CODE` category), `interview_refundable`, and `Usage` (`session`/`interview` constructors with no reads, `counted`, `charge` with no top-up, `refund`) with private raw helpers; add `usage/slots.py` with `open_interview_exists`. Interview over-cap raises 429 `interview_cap_reached` inside `charge`.
Done when: new `tests/usage/test_allowance.py` covers every PRD Acceptance case (charge ok/429/idempotent second charge no-op/interview-linked no-op; refund True/False matrix; prior-month doc; `.counted` after refund and no-op; interview charge 429, refund once, missing doc created, `max(0)` clamp; no reads at construction), and new `tests/usage/test_slots.py` covers open/ended/other user.

## Task 6 — Migrate session call sites; delete `usage/charge.py`
What it is / what it means: R1, R2, R6, R7, D11. Call sites become 1-3 lines.
What changes at a high level: `transition_session` (submit charge, failed-write refund), `fail_run_attempt`, `fail_stale_session`, `discard_failed_upload` and `cancel_session` use `Usage`/`charge_counted` per the PRD call-site map (retry/top-up sites are already gone). Delete `usage/charge.py` with no shims; make `invalid_run_snapshot` private in `pipeline/run.py`. Behavior and stored fields unchanged.
Done when: test_charge removed (replaced by allowance tests); test_failure_refund, test_failure_kind, test_cancel_session, test_deletion, test_start_run, test_state, test_feature_transaction_errors, test_run_input_snapshot pass; `git grep "usage.charge\|usage_charge"` is empty outside agent_files; typecheck and lint clean.

## Task 7 — Migrate interviews to `Usage` and slots
What it is / what it means: R5, D10. Interviews follow the same take/refund shape through the shared class.
What changes at a high level: `create_interview_reserved` calls `open_interview_exists` first, then `Usage.interview(...).charge`, returning `"ok" | "open_exists"`; the over-cap 429 mapping moves into `charge`. `transition_interview` calls `refund(refundable=interview_refundable(...))` and stores the result in `data["refunded"]`. No usage-doc access or `paths.usage_month` remains in `voice/`; `backfill_reservation_month` stays.
Done when: voice service/docs and test_interview_link tests pass, including 429 `interview_cap_reached`, short-interview refund once, and one-open-interview `open_exists`; `git grep usage_month` in API src hits only `usage/` and `utils/paths.py`.

## Task 8 — Docs: `concepts/usage.md` and removals
What it is / what it means: R9, R4, R10, R11. One page explains usage; other docs link to it and drop removed features.
What changes at a high level: add `docs/onolys/concepts/usage.md` per the PRD outline (Audience line, pipeline model, caps, refund table, cancel/delete, failed is terminal, interviews, guarantees, call-site map, one Mermaid flowchart with `Source:`). Turn `session-lifecycle.md` "Monthly charge" and `architecture.md` usage lines into links; remove concurrency, retry and manual start from `public-api.md`, `data-model.md`, `session-lifecycle.md`, `troubleshooting.md`, `glossary.md`, `web-analytics.md` (event table), `local-run.md`; register the page in `concepts/README.md` and `docs/README.md`.
Done when: every claim verified against code per `docs/rules/docs-rules.md`; repo docs/link checks used by CI pass; all PRD Acceptance greps (concurrency, retry, manual start, `usage.charge`) are empty outside agent_files.
