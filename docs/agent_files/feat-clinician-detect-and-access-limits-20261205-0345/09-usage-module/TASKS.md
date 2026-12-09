---
status: draft
summary: Delete the concurrent-run counter, add the Usage class and slots module, migrate session and interview call sites, delete usage/charge.py, document in usage.md
date: 2026-12-09
---
# Tasks: Usage module (SP09)
Source of truth: `09-usage-module/PRD.md`. Removes the concurrency counter everywhere, then centralises every usage-doc read/write and the refund rule in `usage/allowance.py`, and migrates uploads and interviews onto it. SP05 (run queue) is obsolete and is not touched. Existing CI already runs API and web tests; no CI task needed. Tests are written first in every task; locally run only typecheck, lint and the impacted tests.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Remove concurrency counter from the API | none | todo |
| 2 | Remove concurrency from web, OpenAPI and public schema | 1 | todo |
| 3 | `Usage` class and `usage/slots.py` | 1 | todo |
| 4 | Migrate session call sites; delete `usage/charge.py` | 3 | todo |
| 5 | Migrate interviews to `Usage` and slots | 3, 4 | todo |
| 6 | Docs: `concepts/usage.md` and concurrency removal | 2, 4, 5 | todo |

## Task 1 — Remove concurrency counter from the API
What it is / what it means: R4, D8. A user may have any number of runs in flight; the second lifecycle (take/release slot) goes away.
What changes at a high level: delete `active_runs`/`max_active_runs` user fields and `Settings.max_active_runs` (and `.env.example`), `decide_start`/`_at_active_limit`, the run `released` flag, `release_run_slot`/`release_run_in_transaction` and all callers, `reconcile_active_runs`, `list_uids_with_active_runs`, the sweep active-runs scan and `ACTIVE_SCAN_ID`, `start_with_repair`'s concurrent branch, the `"concurrent"` outcome, `HELD_ERROR_CODE`, `CONCURRENT_MESSAGE`, error code `concurrent_runs`, and the held-first-run error write. `_compensate` only marks the run failed. Stored values stay inert.
Done when: concurrency-only tests are deleted and the rest updated (test_start_run, test_run, test_first_run, test_sweep, test_sweep_fairness, test_cancel_session, test_deletion, test_limits, test_errors, test_paths pass); API typecheck and lint clean; grep for the PRD's concurrency names finds nothing in API src.

## Task 2 — Remove concurrency from web, OpenAPI and public schema
What it is / what it means: R4 web and contract parts.
What changes at a high level: drop `concurrent_runs` copy/mapping, the held-first-run and Start-button-for-concurrency UI, and the analytics reason in web; regenerate `openapi.json` and `schema.d.ts`; remove the code from the public error schema and route descriptions.
Done when: updated web tests pass (errors.test, reasonForError.test, SessionPage.test, timeline.test); web typecheck and lint clean; OpenAPI regenerated with no `concurrent_runs`; grep of the PRD concurrency names is clean across web and contracts.

## Task 3 — `Usage` class and `usage/slots.py`
What it is / what it means: R1, R2, R3, D1, D2, D4, D5, D6, D9. New module, not yet wired in.
What changes at a high level: add `usage/allowance.py` with `charge_counted`, `refund_applies` (by `KIND_BY_CODE` category), `interview_refundable`, and `Usage` (`session`/`interview` constructors with no reads, `counted`, `charge`, `refund`) with private raw helpers; add `usage/slots.py` with `open_interview_exists`. `usage/docs.py` and `limits.py` already lost concurrency in task 1. Interview over-cap raises 429 `interview_cap_reached` inside `charge`.
Done when: new `tests/usage/test_allowance.py` covers every case listed in the PRD Acceptance (charge ok/429/idempotent/interview-linked no-op/top-up; refund True/False matrix; prior-month doc; `.counted`; interview charge 429, refund once, missing doc created, `max(0)` clamp; no reads at construction), and `tests/usage/test_slots.py` covers open/ended/other user.

## Task 4 — Migrate session call sites; delete `usage/charge.py`
What it is / what it means: R1, R2, R6, R7, D11. Call sites become 1-3 lines.
What changes at a high level: `transition_session` (submit charge, failed-write refund), `fail_run_attempt`, `fail_stale_session`, `discard_failed_upload`, `retry_step`/`start_run` retry and manual top-up, and `cancel_session` use `Usage`/`charge_counted` per the PRD call-site map. Delete `usage/charge.py` with no shims; make `invalid_run_snapshot` private in `pipeline/run.py`. Behavior and stored fields unchanged.
Done when: test_charge replaced by allowance tests; test_failure_refund, test_failure_kind, test_cancel_session, test_deletion, test_start_run, test_state, test_feature_transaction_errors, test_run_input_snapshot pass; `git grep "usage.charge\|usage_charge"` is empty outside agent_files; typecheck and lint clean.

## Task 5 — Migrate interviews to `Usage` and slots
What it is / what it means: R5, D10. Interviews follow the same take/refund shape through the shared class.
What changes at a high level: `create_interview_reserved` calls `open_interview_exists` first, then `Usage.interview(...).charge`, returning `"ok" | "open_exists"`; the over-cap 429 mapping moves into `charge`. `transition_interview` calls `refund(refundable=interview_refundable(...))` and stores the result in `data["refunded"]`. No usage-doc access or `paths.usage_month` remains in `voice/`; `backfill_reservation_month` stays.
Done when: voice service/docs and test_interview_link tests pass, including 429 `interview_cap_reached`, short-interview refund once, and one-open-interview `open_exists`; `git grep usage_month` in API src hits only `usage/` and `utils/paths.py`.

## Task 6 — Docs: `concepts/usage.md` and concurrency removal
What it is / what it means: R9. One page explains usage; other docs link to it.
What changes at a high level: add `docs/onolys/concepts/usage.md` per the PRD outline (Audience line, pipeline model, caps, refund table, cancel/delete, retry, interviews, guarantees, call-site map, one Mermaid flowchart with `Source:`). Turn `session-lifecycle.md` "Monthly charge" and `architecture.md` usage lines into links; remove concurrency from `data-model.md`, `troubleshooting.md` and any other doc; register the page in `concepts/README.md` and `docs/README.md`.
Done when: every claim verified against code per `docs/rules/docs-rules.md`; the repo docs/link checks used by CI pass; the full acceptance greps (concurrency names, `usage.charge`) are empty outside agent_files.
