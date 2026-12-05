---
status: draft
summary: Monthly UTC caps, upload unit charged at submit on the session doc, one in-transaction refund hook, day-cap code deleted
date: 2026-12-05
---
# Tasks: Monthly caps, charge at submit, refund rules (SP04)
Source of truth: `04-monthly-caps/PRD.md`. Replaces day windows with one calendar-month UTC window, moves the upload charge to submit, and centralises refunds. All tests are written first. Interfaces SP05 needs (submit charge points, slot-only release, retry re-charge) must stay as the PRD lists. Existing CI (`prod-ci.yml`, `repo-checks.yml`) already runs the API, web and terraform suites; no CI task is needed.

| # | Task | Depends on | Status |
|---|---|---|---|
| 1 | Month window, settings, `GET /usage` | none | todo |
| 2 | Charge/refund helpers and refund rule | 1 | todo |
| 3 | Charge at submit (audio complete, transcript PUT) | 2 | todo |
| 4 | Refund hook in failure writers; slot-only release | 2, 3 | todo |
| 5 | Upload file-check refund in `discard_failed_upload` | 2, 3 | todo |
| 6 | Retry re-charge | 3, 4 | todo |
| 7 | Interview month charge and settle refund | 1, 2 | todo |
| 8 | Delete day-cap code; derive `counted`; regenerate contracts | 3-7 | todo |
| 9 | Terraform env vars | 1 | todo |
| 10 | Cost report on month and `charge` fields | 8 | todo |
| 11 | Web: month copy, disable at 0, remove cap-hold UI | 8 | todo |
| 12 | Docs and final deletion grep | 8-11 | todo |

## Task 1 — Month window, settings, `GET /usage`
What it is / what it means: R1, R2, R9 (usage part). Usage lives in `usage/{uid}_{YYYY-MM}` (UTC) with `{uid, month, runs, interviews}`; `runs` keeps its name.
What changes at a high level: add `SESSION_CAP_MONTH=10`, `AI_CAP_MONTH=5` to config/`.env.example`; `limits.py` gets `utc_month`, `resets_at` (first of next month 00:00 UTC), month-only `effective_cap` with `users/{uid}.limits.{eval,interview}.month` override (same tolerant parsing), `decide_charge`, `usage_view`; `usage/docs.py` and `paths.py` point at the month doc; `GET /usage` returns `{eval:{month:Period}, interview:{month:Period}}`. Old `{uid}_{date}` docs are never read.
Done when: unit tests pass for: 11th upload and 6th interview refused; `limits.eval.month` override honoured; malformed override ignored with a warning; `resets_at` is the 1st; `/usage` response shape; December boundary rolls to January.

## Task 2 — Charge/refund helpers and refund rule
What it is / what it means: R5 rule table, D1-D3. Core of the design: charge lives on `session.charge = {month, units, state}` and `charge.state` is the idempotency key.
What changes at a high level: add `charge_in_transaction` and `refund_in_transaction` in `usage/charge.py`, plus a pure `refund_applies(failure)` function. Refund when kind is `transient` or `permanent_internal` (unknown codes included), or code is `speakers_not_separated`; not for other `user_file`. Move `transcription_failed` to `permanent_internal` in `KIND_BY_CODE`. Add `charge` to session models/state and the `monthly_cap_reached` error with `period:"month"`. Refund decrements the doc of `charge.month`, reads before writes.
Done when: tests cover the pure rule for each table row (including stored kind of `transcription_failed`, `no_speech` no refund, unknown code refunds); refund twice decrements once; Nov charge refunded in Dec decrements the Nov doc.

## Task 3 — Charge at submit
What it is / what it means: R3, D5, D6. The upload unit (`n_runs`) is charged in the same transaction as the submit state change.
What changes at a high level: `audio/uploads.complete_upload` (`uploading`/`upload_incomplete` to `validating`) and `sessions/inputs.store_transcript` (`created` to `awaiting_input`) call `transition_session(..., charge=...)`. One transaction does cap check, usage increment, `charge=held`, state change. Over cap writes nothing and returns 429 `monthly_cap_reached`. Interview-linked sessions (`interview_id`) are never charged. Repeat `complete` in `validating` does not charge again.
Done when: tests: audio complete and transcript PUT at cap return 429 with no usage write and unchanged state; below cap usage +`n_runs` and `charge.state=held`; interview-linked session not charged; repeat `complete` charges once; two concurrent submits at 9/10, loser gets 429.

## Task 4 — Refund hook in failure writers; slot-only release
What it is / what it means: R5, D2, charge/refund map rows for run failure, validate/transcribe failure, enqueue failure, stale sweep, delete, leak repair.
What changes at a high level: apply the refund helper inside the same transaction that writes `failed` in `transition_session`/`advance`, `fail_run_attempt` and `fail_stale_session` (no refund if run already `done`). Delete the interview `counted=False` special case in `runner._fail`. `start.py` enqueue failure and `_compensate` release only the `active_runs` slot; `deletion._release_run_slots` and cancel release slot only with no refund; `reconcile_active_runs` is slot only. `start_run` loses usage reads/writes and the `daily_cap` outcome.
Done when: one unit test per path, each asserting usage decremented once and a second invocation changing nothing: system failure at validate; at transcribe; `fail_run_attempt`; `speakers_not_separated`; generic permanent code; run-enqueue failure; stale sweep. Non-refund tests: `no_speech`, cancel in `validating` and `running`, delete after submit, `report_ready` with `tips_failed`. `transcription_failed` at transcribe refunds.

## Task 5 — Upload file-check refund in `discard_failed_upload`
What it is / what it means: R5 owner decision. Rejected uploads cost nothing.
What changes at a high level: `discard_failed_upload` reads the usage doc of `charge.month` before any write, refunds when `charge.state=="held"`, then tombstones. The `UploadFailedError` redelivery path returns early on the tombstone and refunds nothing twice. Interview-linked sessions refund nothing. Replace the `validate.py` docstring "Nothing was counted." with "The upload unit is refunded in the same transaction."
Done when: tests for each of `audio_unreadable`, `unsupported_audio`, `audio_too_large`, `audio_too_long`: usage decremented once, repeat/redelivery changes nothing, interview-linked session refunds nothing; a test asserts the docstring no longer says "Nothing was counted".

## Task 6 — Retry re-charge
What it is / what it means: R6, D4. A refunded `failed` session is charged again when retried; net one unit per delivered report.
What changes at a high level: `POST /retry` calls `charge_in_transaction` in the transaction that moves the session out of `failed`; over cap gives 429 `monthly_cap_reached` and the retry is not counted. The old `create_run(retry_max)` reserve path and `reserve`/`Reservation` are no longer used for usage.
Done when: tests: refunded session re-charges on retry; 429 at cap leaves session `failed` with retry count unchanged; retry of a session whose charge is still held does not double charge.

## Task 7 — Interview month charge and settle refund
What it is / what it means: R4, R7, D7. Interview unit charged on the month doc; refund moves into the settle transaction with no per-day or per-month refund cap.
What changes at a high level: `voice/service.create_interview_reserved` charges the month doc and stores `reservation_month`; over cap returns 429 `interview_cap_reached` with "this month" message. Settle (ended/abandoned under `AI_ABANDON_COUNT_SECONDS`) decrements `reservation_month` in the same transaction as `transition_interview`; the separate `release()` txn and `interview_refunds` are removed. Create-time enqueue failure refunds through the same path.
Done when: tests: interview ended under threshold; abandoned under threshold; create enqueue failure each refund once and a second invocation changes nothing; over threshold no refund; 6th interview refused; month-boundary refund hits `reservation_month`.

## Task 8 — Delete day-cap code; derive `counted`; regenerate contracts
What it is / what it means: R8, R9, D8. Complete removal, no migration or compat.
What changes at a high level: delete day caps/windows/overrides, `AI_REFUNDS_PER_DAY`, `interview_refunds`, `decide_cancel`/`CancelCharge`, `release_usage`, `reserve`/`Reservation`, `RunDoc.{cap_date,counted,units,unit_kept}`, run-start cap check and `exempt` logic, `daily_cap_reached`, `HELD_ERROR_CODE["daily_cap"]`. `counted` (status doc, `SessionError`, cancel result) is derived: true iff `charge.state=="held"`. Regenerate `openapi.json`, `docs/contracts/public/`, `schema.d.ts`; leave `concurrent_runs`, `StartOutcome` `concurrent`, `POST /runs`, `reconcile_active_runs` untouched.
Done when: `counted` derivation tests (held true, refunded/none false) and cancel-result test pass; API suite green; `check:api` passes on regenerated contracts.

## Task 9 — Terraform env vars
What it is / what it means: R11.
What changes at a high level: rename `SESSION_CAP_DAY`/`AI_CAP_DAY` to `SESSION_CAP_MONTH`/`AI_CAP_MONTH` in root and module `variables.tf`, `main.tf`, `services.tf`, and the tftest guard; null still omits the env var.
Done when: `terraform test` passes asserting the new names are set and that null omits them, and no `*_CAP_DAY` remains in infra.

## Task 10 — Cost report on month and `charge` fields
What it is / what it means: Architecture note; the report reads deleted run fields and day counters.
What changes at a high level: `sources/usage.py`, `layers.py`, `scenario.py`, `design.toml` read session `charge` grouped by `charge.month` and `usage` docs by `month`; the counter check applies to whole-month windows only; worst-case scenario becomes per month.
Done when: cost-report tests pass, including the static guard against config defaults (10/5), the month-window counter check, and the scenario.

## Task 11 — Web: month copy, disable at 0, remove cap-hold UI
What it is / what it means: R10, D6.
What changes at a high level: `features/usage/*`, `NewSessionChooser`, `NewInterviewPage`, `capText.ts` show "N of M left this month"; `monthly_cap_reached`/`interview_cap_reached` copy says "this month" with the reset date; start disabled at 0 left from `GET /usage`; a 429 at submit shows the error and the session stays `created`/`uploading`. Remove `daily_cap_reached` branches in `SessionPage`/`timeline`. `CancelLink` copy B reads "counts toward this month's limit" and applies from `validating`. Update `api/errors.ts`, `reasonForError.ts`, `Settings.tsx`.
Done when: web tests pass for usage copy, disabled-at-0, 429 error display with state unchanged, `CancelLink` copy and the validating trigger, error-copy and `reasonForError`; no cap-hold UI remains.

## Task 12 — Docs and final deletion grep
What it is / what it means: Docs list from the PRD and the acceptance grep.
What changes at a high level: update `data-model`, `public-api`, `configuration`, `cost-report`, `session-lifecycle` (rejected file costs nothing), `troubleshooting`, and the `architecture.md` usage sentence.
Done when: the PRD grep for `daily_cap_reached|session_cap_day|ai_cap_day|ai_refunds_per_day|interview_refunds|cap_date|unit_kept|decide_cancel|utc_date` over `onolys scripts docs` (excluding `agent_files`, `node_modules`) returns nothing; the docs rules checks in `repo-checks.yml` pass.

## Owner-only
Owner: if any environment sets a `session_cap_day` Terraform override, rename it to `session_cap_month` before apply (none found in repo `[verified: grep session_cap_day *.tfvars → 0 files]`).
