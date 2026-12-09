---
status: approved
summary: Calendar-month UTC caps (upload 10, interview 5), upload unit charged at submit on the session doc, one refund hook on every failure path (incl. STT failure and upload file-check discard), day-cap code deleted
date: 2026-12-05
---
# PRD: Monthly caps, charge at submit, refund rules (SP04)

**Repo/branch:** onolys, `feat/clinician-detect-and-access-limits` (PR 4 of 8, Phase 2)
**Depends on:** none (brief `../brainstorm.md`, decisions #10-#14, #24-#28 locked). Must merge before SP05 (same files).
**Owns:**
- API: `usage/{limits,charge,docs}.py`, `pipeline/reservations.py`, `pipeline/start.py` (cap branches only), `pipeline/run.py` (`fail_run_attempt`), `sessions/{lifecycle,sweep,deletion,creation,inputs,models,state}.py`, `audio/uploads.py`, `audio/validate.py` (docstring only), `voice/{service,docs}.py`, `runs/docs.py`, `routes/{usage,sessions,runs}.py`, `tasks/runner.py`, `utils/{config,constants,errors,paths}.py`, `.env.example`.
- Web: `features/usage/*`, `features/dashboard/NewSessionChooser.tsx`, `features/interview/{capText.ts,NewInterviewPage.tsx}`, `features/session/{SessionPage.tsx,timeline.ts,CancelLink.tsx}`, `api/errors.ts`, `app/analytics/reasonForError.ts`, `features/settings/Settings.tsx`.
- Infra: `onolys/infra/{variables.tf,main.tf}`, `modules/environment/{variables.tf,services.tf}`, `tests/environment.tftest.hcl`.
- Scripts: `scripts/cost_report/{sources/usage.py,layers.py,scenario.py,design.toml}` + tests (they read the deleted fields).
- Generated: `onolys/api/openapi.json`, `docs/contracts/public/`, `onolys/web/src/api/schema.d.ts`.
- Docs (`docs/`): `onolys/reference/{data-model,public-api,configuration,cost-report}.md`, `onolys/concepts/session-lifecycle.md`, `troubleshooting.md`, `architecture.md` (usage sentence).
- **Shared with SP05:** `pipeline/{reservations,start,run}.py`, `sessions/sweep.py`, `SessionPage.tsx`, `timeline.ts`, `api/errors.ts`. SP05 rebases on this PR.

## TL;DR
Replace day windows with one calendar-month UTC window. The upload unit moves from run start to the submit click and lives on the session doc (`charge`), so a single hook can refund it exactly once on any failure before the report. Interview stays charged at create; its refund moves into the settle transaction and loses the per-day refund cap. All day-cap code, settings and `usage/{uid}_{date}` reads are deleted.

## Problem
Caps are per day, the upload unit is spent when a run starts (late, and awaiting a manual Start), cancel charges a unit by state, and refunds are scattered over five code paths with different rules. Brief #10-#14, #24-#28 define the target.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| Month window, two independent limits, per-user override | Week/day caps, admin UI |
| Charge at submit, atomically with the state change | Holding a session for cap (removed) |
| One refund rule table, one in-transaction hook, never twice | Queue / "Waiting" / auto-start (SP05) |
| Delete old code completely; no migration | Producing the detection failure (SP07) or the credits code (SP06) |

## Requirements
**R1 Window.** `usage/{uid}_{YYYY-MM}` (UTC) `{uid, month, runs, interviews}`. `runs` = upload units (stored name kept; no migration). Old `{uid}_{date}` docs are never read.
**R2 Settings.** `SESSION_CAP_MONTH=10`, `AI_CAP_MONTH=5`. Override `users/{uid}.limits.{eval,interview}.month` (same tolerant parsing as today). `resets_at` = first of next month 00:00 UTC.
**R3 Charge at submit.** Upload unit = `session.n_runs` (as today: an n_runs run costs n_runs). Submit points: audio `POST /audio/complete` (the `uploading`/`upload_incomplete` to `validating` transition) and `PUT /transcript` (`created` to `awaiting_input`). Cap check, usage increment, `session.charge = {month, units, state: "held"}` and the state change commit in ONE transaction. Over cap: nothing written, 429 `monthly_cap_reached` (`period: "month"`). Interview-linked sessions (`interview_id` set) are never charged (replaces `counted=False`). Repeat `complete` (state already `validating` after a queue error) does not charge again.
**R4 Interview.** Charged inside `create_interview_reserved` on the month doc; the interview stores `reservation_month`. Over cap: 429 `interview_cap_reached`, message "this month".
**R5 Refund rule** (table below is superseded by the 2026-12-09 owner decisions, see D3: per-error-code registry `.refund`; `session_too_long`/`invalid_coded_span`/`invalid_parameters` now refund; unknown codes keep the unit) (one pure function over the stored failure, applied in the same transaction that writes `failed`, only when `charge.state == "held"`; sets `refunded`, decrements the doc of `charge.month`):

| Failure | Refund |
|---|---|
| kind `transient` or `permanent_internal` (any system error; unknown code falls here) | yes |
| `speakers_not_separated` | yes |
| `transcription_failed` (STT provider failed after retries; moved out of `user_file` to `permanent_internal` in `KIND_BY_CODE`, owner decision: system failure) | yes |
| upload file-check failures `audio_unreadable`, `unsupported_audio`, `audio_too_large`, `audio_too_long` (validate step discards the session via `discard_failed_upload`; the refund is applied inside that discard transaction, owner decision) | yes |
| other `user_file` (`no_speech`, `invalid_coded_span`, `session_too_long`, `invalid_parameters`) | no |
| user cancel, delete after submit | no |
| anything after the report is published (e.g. `tips_failed`; session is `report_ready`, not `failed`) | no |

Upload file-check discard: `discard_failed_upload` already reads the session in its transaction; it additionally reads the usage doc of `charge.month` first (all reads before writes), and refunds when `charge.state == "held"` before tombstoning the session. Interview-linked sessions hold no charge, so nothing refunds there (the interview unit is relinked as today). The `UploadFailedError` retry/redelivery path resumes from the tombstone and refunds nothing twice (guard: `charge.state`, and the tombstone returns early). The `validate.py` docstring line "Nothing was counted." is replaced by "The upload unit is refunded in the same transaction." and `troubleshooting.md` / `session-lifecycle.md` notes say a rejected file costs nothing.

SP07 detection failure and SP06 `provider_credits_exhausted` need no change here: they raise `PermanentError(<code>)`, the code is not `user_file`, so the rule refunds.
**R6 Retry.** A refunded `failed` session re-charges when `POST /retry` moves it out of `failed` (same transaction as the state change; 429 `monthly_cap_reached` if full, retry not counted). Net: one unit per delivered report.
**R7 Interview refund.** Ended/abandoned under `AI_ABANDON_COUNT_SECONDS` refunds; no per-day or per-month refund cap. Decrement is in the settle transaction, hitting `reservation_month`. Create-time enqueue failure also refunds (same path, "always" policy).
**R8 Deletions.** Day caps/windows/overrides, `AI_REFUNDS_PER_DAY`, `interview_refunds`, `decide_cancel`/`CancelCharge`, `release_usage`, `reserve`/`Reservation`, `RunDoc.{cap_date,counted,units,unit_kept}`, the run-start cap check and `exempt` logic, `daily_cap_reached`, `HELD_ERROR_CODE["daily_cap"]`, the cap-hold UI.
**R9 API.** `GET /usage` returns `{eval: {month: Period}, interview: {month: Period}}`. `counted` (status doc, `SessionError`, cancel result) stays, derived: true iff `charge.state == "held"`. Breaking changes accepted.
**R10 Web.** "N of M left this month"; `monthly_cap_reached` / `interview_cap_reached` copy says "this month" with the reset date; upload/interview start disabled at 0 left (from `GET /usage`); a 429 at submit shows the error and the session stays `created`/`uploading`. `CancelLink` copy B reads "counts toward this month's limit" and applies from `validating` (charged states), not from transcription.
**R11 Infra.** `SESSION_CAP_DAY`/`AI_CAP_DAY` become `SESSION_CAP_MONTH`/`AI_CAP_MONTH` (module vars, root var, `services.tf`, tftest guard); null still omits the env var.

## Architecture
```
submit (audio complete | transcript PUT | interview create | retry out of failed)
  txn: read user+usage(month)+session -> cap check -> usage += units; session.charge=held; state change
failure -> failed   (3 writers: transition_session/advance, fail_run_attempt, fail_stale_session)
  same txn: refund_applies(error) and charge.state==held -> usage[charge.month] -= units; charge.state=refunded
```
- **Why on the session, not the run:** a run does not exist before transcription; the guard (`charge.state`) is the idempotency key, so a redelivered task, sweep and cancel race can each try, only the first commit changes anything. All reads (usage doc) precede writes in each txn.
- `usage/charge.py` keeps: `charge_in_transaction(txn, ...)`, `refund_in_transaction(txn, ...)`, slot release (active_runs only). `usage/limits.py` keeps: `effective_cap`, `decide_charge`, `utc_month`, `resets_at`, `usage_view`.
- `start_run` loses its usage reads/writes and `daily_cap` outcome; it still reserves the `active_runs` slot (`concurrent`).
- Cost report reads `runs[].{counted,units,unit_kept,cap_date}` and day counters `[VERIFIED: scripts/cost_report/sources/usage.py:24-28]`; it switches to session `charge` fields grouped by `charge.month` and `usage` docs by `month`; counter check applies to whole-month windows only. Worst-case scenario becomes per month.

### Charge and refund map (current to new)
| Point | Today | New |
|---|---|---|
| Upload charge | `reservations.start_run` +`units` on day doc, interview-linked exempt `[verified: reservations.py:100-146]` | Submit txn (R3); deleted from `start_run` |
| Cancel | `lifecycle.cancel_session` +1 by state via `decide_cancel` | No charge, no refund; `counted` read from `charge` |
| Interview charge | `voice/service.create_interview_reserved` day doc | Same txn, month doc |
| Run failure | `run.fail_run_attempt` `should_refund` (user_file refunds iff no LLM) | R5 hook |
| Validate/transcribe failure | `runner._fail` to `advance(FAILED)`, nothing charged; interview sets `counted=False` | R5 hook inside `transition_session`; interview special-case deleted; `transcription_failed` refunds |
| Upload file-check failure | `discard_failed_upload` deletes the session, "Nothing was counted" | R5 refund inside `discard_failed_upload` txn |
| Enqueue failure | `start.py` `release_once(..., True)` / `_compensate` then `advance(FAILED)` | slot release only; refund via hook on `advance(FAILED)` |
| Stale sweep | `fail_stale_session` refunds unless run `done` | R5 hook (no refund if run already `done`) |
| Delete | `deletion._release_run_slots` refunds never-started runs | slot release only, no refund |
| Leak repair | `reconcile_active_runs` sets `unit_kept` | slot only |
| Interview settle | `transition_interview` + separate `release()` txn, per-day refund cap | one txn, no cap |
| Retry | `create_run(retry_max)` reserves (429 or free) | R6 re-charge |

## Interfaces left for SP05
- **Submit charges** in `audio/uploads.complete_upload` and `sessions/inputs.store_transcript` (via `transition_session(..., charge=...)`). Queue/auto-start must not charge.
- **Release** remains `usage/charge.release_run_slot` / `release_run_in_transaction` (slot only, no refund arg): the single place to hook "auto-start oldest queued". Also `fail_run_attempt`, `fail_stale_session`, `cancel_session`, `deletion._release_run_slots`, `start._compensate`.
- Retry that SP05 queues instead of 429 must call `charge_in_transaction` in the txn that leaves `failed` (R6).
- I leave `concurrent_runs`, `StartOutcome` `concurrent`, `HELD_ERROR_CODE["concurrent"]`, `capReached` (concurrent only), `POST /runs`, and `reconcile_active_runs` untouched.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| D1 | Where the charge lives | `session.charge` (month, units, state) | On run doc; separate ledger doc | Run absent at submit; one idempotency key |
| D2 | Refund placement | Inside the failing transaction, three writers share one helper | Separate txn after (as today) | A crash between would leak or double |
| D3 | Refund by failure kind | **Superseded (later owner decision, 2026-12-09): refund per error code via the `ErrorCode` registry `.refund`; only `no_speech` keeps the unit; unknown codes keep it; upload rejections always refunded; `session_too_long`, `invalid_coded_span`, `invalid_parameters` refund. 6000-word limit removed; 25-min check early (create + audio validate); `reservation_date` backfill deleted (no legacy).** ~~Refund unless `user_file` (except `speakers_not_separated`); `transcription_failed` reclassified as `permanent_internal`; upload file-check discards refund explicitly; unknown codes refund~~ | Allowlist of refundable codes | New codes (06, 07) refund with no edit |
| D4 | Retry after refunded failure | Re-charge at retry | Free retry; keep charge through transient failures | Free retry = free report; holding a charge on a failed session breaks "refund on failure" |
| D5 | Units | `n_runs` per submit | Always 1 | Preserves today's rule (n_runs 1-5 `[verified: routes/sessions.py:40]`) |
| D6 | Cap UX | 429 at submit; web disables at 0 left | Extra early check on `POST /audio` | One authoritative check, no duplicate logic |
| D7 | Interview refund decrement | Same txn as settle | Keep `release()` | Removes the crash window |
| D8 | `counted` field | Keep, derive from `charge` | Remove | Web copy and contract already use it |

## Manual steps
Owner: if any environment sets a `session_cap_day` Terraform override, rename it to `session_cap_month` before apply (none found in repo `[verified: grep session_cap_day *.tfvars → 0 files]`).

## Risks / Open Questions
- [RESOLVED: `transcription_failed` IS refunded; moved out of `user_file` in `KIND_BY_CODE` to `permanent_internal` (owner)]
- [RESOLVED: upload file-check failures (`audio_unreadable`, `unsupported_audio`, `audio_too_large`, `audio_too_long`) ARE refunded inside the `discard_failed_upload` transaction; `validate.py` docstring and docs fixed (owner)]
- [RESOLVED: cap race] Two submits at 9/10: both read the usage doc in a transaction, Firestore aborts and retries one; the loser gets 429.
- [RESOLVED: month boundary] Refunds hit `charge.month` / `reservation_month`, not the current month.
- [DEFERRED] Rename stored field `runs` to `uploads`; not needed, kept to avoid churn.

## Acceptance Criteria
- `grep -rniE "daily_cap_reached|session_cap_day|ai_cap_day|ai_refunds_per_day|interview_refunds|cap_date|unit_kept|decide_cancel|utc_date" onolys scripts docs --include=* ` (excluding `agent_files`, `node_modules`) returns nothing; OpenAPI/contracts regenerated and `check:api` passes.
- Audio complete and transcript PUT at the cap: 429 `monthly_cap_reached`, no usage write, session state unchanged; below cap: usage +`n_runs`, `charge.state=held`. Interview-linked session: no charge. Repeat `complete`: no second charge.
- One unit test per refund path, each asserting usage decremented once and a second invocation changes nothing: system failure at validate step; at transcribe step; at run (`fail_run_attempt`); `speakers_not_separated`; generic permanent code (stand-in for SP07/SP06); run-enqueue failure; stale sweep; interview ended under threshold; interview abandoned under threshold; interview create enqueue failure.
- Refund tests also cover: `transcription_failed` at the transcribe step (kind now `permanent_internal`, test the stored kind); each of `audio_unreadable`, `unsupported_audio`, `audio_too_large`, `audio_too_long` via `discard_failed_upload` (usage decremented once, repeat/redelivery changes nothing, interview-linked session refunds nothing); `validate.py` docstring no longer says "Nothing was counted".
- Non-refund tests: `no_speech`, user cancel in `validating` and `running`, delete after submit, session `report_ready` with `tips_failed`.
- Retry: refunded session re-charges, 429 at cap leaves it `failed` with retry count unchanged. Month-boundary test: charge in Nov, refund in Dec decrements Nov. 11th-in-month and 6th interview refused; override `limits.eval.month` honoured; malformed override ignored with warning.
- `GET /usage` returns `month` periods with `resets_at` on the 1st; web shows "N of M left this month"; cap-hold UI gone (`daily_cap_reached` branches in `SessionPage`/`timeline`); error-copy and `reasonForError` tests updated.
- `terraform test` passes with `SESSION_CAP_MONTH`/`AI_CAP_MONTH`; cost-report tests (static guard vs config defaults, scenario) pass.
