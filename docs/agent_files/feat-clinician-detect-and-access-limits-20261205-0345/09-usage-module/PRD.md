---
status: approved
summary: One usage module. Submit takes a unit (cap checked there only); the unit is held until a refund (our failure, final, nothing restarts after it) or the report is delivered. Usage class (lazy, no reads at construction) owns every usage-doc read/write and the refund rule (from error category). Also deleted: concurrent-run counter (active_runs), user-facing session retry (POST /retry), manual start (POST /runs); a failed session is terminal, the user uploads again (new unit). SP05 (run queue) scrapped, absorbed here as deletions only. One-open-interview check kept in usage/slots.py.
date: 2026-12-09
---
# PRD: Usage module

**Repo/branch:** onolys, `feat/cdal-04-monthly-caps` (PR #208, same branch)
**Depends on:** SP04 (`../04-monthly-caps/PRD.md`), same branch.
**Supersedes:** SP05 (`../05-run-queue/PRD.md`, PR #209) is scrapped (owner, 2026-12-09): no queue, no `queued` state. This PRD absorbs only what is still needed: the concurrency removal (R4) and the retry / manual-start deletions (R10, R11). SP05's PRD is not edited here; PR #209 is closed.

## TL;DR
The model is a pipeline with one start and one end for usage:
1. **Submit** takes 1 unit from the user's monthly allowance (10 → 9 left), cap checked here and only here. Session gets `charge = held`.
2. Everything downstream (validate, transcribe, run, report) never reads usage or checks the cap.
3. **Refund** gives the unit back only when the pipeline fails for a reason that is not the user's fault. It is the final step: processing ends (only cleanup follows) and nothing ever restarts the session. `charge = refunded`.
4. Report delivered, user cancel, or delete after submit: the unit stays used.

A failed session is terminal. There is no retry: the user uploads again, which is a new submit and takes a new unit (cap checked). There is no manual start: with no concurrency limit and no retry, the first run always starts automatically.

Interviews follow the same shape: unit taken at create, refunded if the interview was too short.

There is no concurrent-run limit: a user may have any number of runs in flight. The `active_runs` counter and everything around it is deleted. One open voice interview at a time stays (a check, not a counter).

## Problem
Owner review of PR #208: usage should live in one place; call sites carry too much Firestore plumbing (read usage doc, user doc, month, then a ~10-arg call); interviews bypass `usage/charge.py`; the refund rule for interviews lives in `voice/docs.py`; a concurrency counter (`active_runs`) adds a second lifecycle (take slot / release slot) to every run path, a sweep repair, and SP05's whole queue, for a scale that does not need it.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| One module owns every usage-doc read/write and every refund decision (`usage/allowance.py`) | Billing / money |
| Call sites 1-3 lines; future call sites stay 1-3 lines | Changing `GET /usage` URL or shape |
| Uploads and interviews share one `Usage` class | Async/event consumer, ledger doc |
| Delete the concurrent-run counter, session retry and manual start, with all plumbing (API, web, docs) | Renaming stored `runs` field (deferred) |
| `docs/onolys/concepts/usage.md` is the single explanation | Changing which failures refund, cancel/delete (no refund), interview refund threshold |
| | Task-queue/worker transient retries (redelivery, backoff, `RetryableError`, `RETRYABLE_CODES`, `retry_count` task arg in `tasks/runner.py`, `RETRY_SLACK_S`): kept, not this feature |

## Requirements
**R1 Layout.** `usage/limits.py`: caps, UTC month, per-user overrides, `decide_charge`, `usage_view` (loses `decide_start`, `_at_active_limit`). `usage/allowance.py`: `Usage` class, `charge_counted`, `refund_applies` (from `usage/charge.py`), `interview_refundable` (from `voice/docs.py`); raw helpers private. `usage/slots.py`: `open_interview_exists` only. `usage/docs.py`: loses `active_runs`, `max_active_runs`. `usage/charge.py` deleted, no shims.
**R2 Refund rule lives in usage, per error code (superseded by later owner decisions, 2026-12-09).** Callers pass the failure (anything with `.code`); `refund_applies` decides from the `ErrorCode` registry `.refund` flag, not from an error category or `KIND_BY_CODE`. Only `no_speech` keeps the unit; unknown codes keep it (fail closed); upload rejections (`audio_unreadable`, `unsupported_audio`, `audio_too_large`, `audio_too_long`) are always refunded; `session_too_long`, `invalid_coded_span`, `invalid_parameters` refund. No caller decides refund-or-not by itself except passing `refundable=False` when the report was already delivered (a `done` run), which keeps the unit. Also decided 2026-12-09: the 6000-word limit is removed; the 25-minute check runs early (at create and at audio validate).
~~Original: via the existing category map (`tasks/errors.py` `KIND_BY_CODE` / `kind_for_code`: `user_file` keeps the unit except `speakers_not_separated`; `transient`, `permanent_internal`, unknown codes refund).~~
**R3 `Usage` class.** Only thing call sites use for charge/refund. No reads at construction (no extra reads on paths that never charge/refund). `charge`/`refund` do their own reads, then writes; callers call them before their own first write in the transaction (Firestore reads-before-writes), documented in the docstring.
**R4 Remove concurrency counter.** Delete: `users/{uid}.active_runs` and `max_active_runs` (UserDoc fields, writes), `Settings.max_active_runs`, `decide_start`/`_at_active_limit`, run `released` flag and `release_run_slot`/`release_run_in_transaction` and every call (cancel, sweep, publication, `fail_run_attempt`, deletion `_release_run_slots`, `start._compensate` keeps marking the run failed only), `reconcile_active_runs`, `list_uids_with_active_runs`, the sweep's active-runs scan/checkpoint (`ACTIVE_SCAN_ID`), `start_with_repair`'s concurrent branch, `StartOutcome` `"concurrent"`, `HELD_ERROR_CODE["concurrent"]`, `CONCURRENT_MESSAGE`, error code `concurrent_runs` (OpenAPI enum, public error schema, route descriptions), the held-first-run error write in `start_run`. Web: `concurrent_runs` copy/mapping, held-first-run / Start-button-for-concurrency UI, analytics reason. Tests asserting concurrency behavior are deleted; others updated. Stored `active_runs` values on existing user docs are left as inert data (no migration). Files today (none under `onolys/firebase`):
- API src (`onolys/api/src/onolys_api/`): `pipeline/{reservations,run,start}.py`, `routes/{runs,sessions}.py`, `sessions/{deletion,lifecycle,publication,sweep}.py`, `usage/{charge,docs,limits}.py`, `utils/{config,constants,errors,paths}.py`; also `onolys/api/.env.example`, `onolys/api/openapi.json`
- API tests (`onolys/api/tests/`): `helpers/document_builders.py`, `pipeline/{test_create_run,test_first_run,test_real_flow,test_run_input_snapshot,test_run,test_start_run}.py`, `sessions/{test_cancel_session,test_cross_instance,test_deletion,test_failure_kind,test_feature_transaction_errors,test_interview_link,test_state,test_sweep_fairness,test_sweep}.py`, `usage/{test_charge,test_failure_refund,test_limits}.py`, `utils/{test_errors,test_paths}.py`
- Web (`onolys/web/`): `src/api/{errors.ts,schema.d.ts}`, `src/app/analytics/reasonForError.ts`, `src/features/session/timeline.ts`, `tests/api/errors.test.ts`, `tests/app/analytics/reasonForError.test.ts`, `tests/features/session/{SessionPage.test.tsx,timeline.test.ts}`
- Docs: `docs/contracts/public/errors/public-error-response.schema.json`, `docs/onolys/reference/data-model.md`, `docs/troubleshooting.md`
**R5 Interviews.** `create_interview_reserved`: `slots.open_interview_exists` first (returns `"open_exists"` as today), then `Usage.interview(...).charge(defaults=...)`. `transition_interview`: `Usage.interview(...).refund(refundable=interview_refundable(data, now, threshold_s))`, result stored in `data["refunded"]`. No `paths.usage_month` or usage-doc access left in `voice/`. ~~`backfill_reservation_month` stays in `voice/docs.py`.~~ Later owner decision 2026-12-09: the `reservation_date`/`reservation_month` backfill is deleted (no legacy docs), so interview docs are read as stored.
**R10 Remove session retry (owner D13).** Delete `POST /sessions/{id}/retry` and everything behind it. A failed session is terminal; stored `retry_count` values stay inert (no migration). Verified by grep, files today:
- API src (`onolys/api/src/onolys_api/`): `routes/sessions.py` (route, `RetryStarted`, `retries_left` on session detail, retry text in descriptions), `pipeline/start.py` (`retry_session`, retry branch and `retry_max` of `create_run`, `retry_allowed` import, `retries_left`), `pipeline/reservations.py` (`retry_step`, `StartPolicy.retry_max`, retry branch of `start_run`, `retry_count` bump, `retry_allowed` use, the re-charge at retry), `sessions/models.py` (`retry_allowed`, `retries_left` computation, `SessionDoc.retry_count`), `sessions/state.py` (`session.retry_count`), `sessions/sweep.py` (`retry_count` read), `tasks/handlers.py` + `audio/validate.py` + `transcription/transcribe.py` (`TaskPayload.retry`, task-name `-r{n}` suffix, carried only for user retry), `utils/constants.py` (`MAX_SESSION_RETRIES`, `RETRY_STEP_STATES`), `utils/api_docs.py` (retrySession entry), `onolys/api/openapi.json` (`/retry`, `RetryStarted`; regenerate), `tools/gen_contracts.py` if it lists retry models
- API tests (`onolys/api/tests/`): delete `pipeline/test_retry.py`, `pipeline/test_retry_dispatch.py`; update `pipeline/{test_reservations,test_run_input_snapshot,test_first_run}.py`, `test_isolation.py` (`/retry` row), `test_public_contract.py`, and any `retry_count` / `retries_left` assertions
- Web (`onolys/web/`): `src/features/session/RetryButton.tsx` and `tests/features/session/RetryButton.test.tsx` deleted; `SessionPage.tsx` (`retry` mutation, `resetRetry`, `retriesLeft`, `retryError`, `failure.action === "retry"` branch, `useUsage` enable on retry); `src/api/errors.ts` (`FailureAction "retry"`, `retries_left` branch: failed becomes new-session / upload-different only), `src/api/statusListener.ts` + `src/features/session/useSessionStatus.ts` (`retries_left`), `src/constants.ts` (`RETRY_COUNTDOWN_S`), `src/app/analytics/events.ts` (`coding_retry`), `src/api/schema.d.ts` (regenerate), `tests/features/session/SessionPage.test.tsx` (retry cases), `tests/e2e/session-fixtures.cjs` (`retryFailedRun`) and its use in `tests/e2e/journeys.spec.cjs`
- Docs: `docs/contracts/public/sessions/session-detail.schema.json` (`retries_left`), `docs/onolys/reference/{public-api,data-model}.md`, `docs/onolys/concepts/session-lifecycle.md` (Retry sections), `docs/onolys/implementation/web-analytics.md` (`coding_retry`), `docs/troubleshooting.md`, `docs/glossary.md`
- Kept (not this feature): `upload_retry`, `UploadSlot` "Retry upload", `uploader` auto-retry, `useSessionStatus` re-subscribe, `queryClient` retry, `RetryableError`, `RETRYABLE_CODES`, worker redelivery/backoff in `tasks/runner.py` + `external/cloud_tasks/queue.py`, `RETRY_SLACK_S` in sweep.
**R11 Remove manual start (owner D14).** Delete `POST /sessions/{id}/runs` and the manual-run policy. First run always auto-starts (the caller that already starts it on the final rating/speaker step stays, via `start_run`/`create_run` with the first-run policy only). `Usage.charge` has no top-up. `GET /sessions/{id}/runs`, `GET /runs/{run_id}` stay. Verified files today:
- API src: `routes/runs.py` (`start_run` route, `RunRequest` if present, `RunStarted`), `pipeline/start.py` (`create_run` manual policy, `first_run_held`, `MANUAL_RUN_STATES` use; `create_run` may collapse into the single first-run start), `pipeline/reservations.py` (manual policy branch of `start_run`), `utils/constants.py` (`MANUAL_RUN_STATES`), `utils/api_docs.py` (startRun), `onolys/api/openapi.json` (`/runs` POST, `RunStarted`; regenerate), `tools/gen_contracts.py` (`RunStarted`)
- API tests: `pipeline/{test_create_run,test_start_run,test_first_run,test_run_input_snapshot}.py`, `routes/test_runs.py`, `test_public_contract.py` (`startRun`), `test_isolation.py`, `test_public_bodies_forbid.py`, `test_acceptance_flow.py`, `test_service_modes.py`, `sessions/{test_cancel_session,test_failure_kind}.py` (update)
- Web: `SessionPage.tsx` (`run` mutation, Start button, `runError`, `resetRun`), `src/features/session/timeline.ts` (held-start state "`awaiting_input` held by another running rating: offer Start", `freeRun` stays: verified, not only for Start), `src/api/schema.d.ts`, `tests/features/session/{SessionPage,timeline}.test.*`
- Docs/contracts: `docs/contracts/public/runs/{run-request,run-started}.schema.json` (delete, drop from `gen_contracts.py`), `docs/onolys/reference/public-api.md` (`POST /v1/sessions/{id}/runs`), `docs/onolys/concepts/session-lifecycle.md`, `docs/local-run.md` ("held" line), `docs/troubleshooting.md`
- Verified `freeRun` (web) / `free_run` (API session detail): set from `interview_id`; its only web use is `CancelLink` (interview-linked sessions always get cancel dialog variant A; `SessionPage.tsx` passes it); API test `test_session_detail_exposes_free_run`, e2e `interview.spec.cjs`. Not tied to the Start button or manual run, so it is kept; only the retry wording in the API field description goes (R10).
- Generated contracts: `onolys/api/openapi.json` and `docs/contracts/public/**` come from `onolys/api/tools/gen_contracts.py` (CI checks `git diff --exit-code`): regenerate, never hand-edit; `onolys/web/src/api/schema.d.ts` is regenerated from OpenAPI.
- Not touched: engine `RunRequest` (`onolys/engine`, different type, internal API of the engine), eval (`eval/`, no call to either endpoint; `startRun` in `eval/web/NewRun.tsx` is an unrelated local function).
**R6 `invalid_run_snapshot`** (only caller `pipeline/run.py`) becomes private in `pipeline/run.py`.
**R7 Unchanged:** Firestore usage/charge fields, `charge.state` idempotency, interview state-change idempotency, 429 bodies (`monthly_cap_reached`, `interview_cap_reached`), one transaction per state change, stored `error.counted` / `cancel.counted` meaning, refund table, `GET /usage`.
**R8 Tests:** existing tests updated freely (owner: tests may change). New `tests/usage/test_allowance.py`, `tests/usage/test_slots.py` (see Acceptance).
**R9 Docs:** new `docs/onolys/concepts/usage.md`; `session-lifecycle.md` "Monthly charge" and `architecture.md` usage lines become links; remove concurrency from `reference/data-model.md`, `troubleshooting.md`, any other doc; register `usage.md` in `concepts/README.md` and `docs/README.md` (hand-maintained list). Follow `docs/rules/docs-rules.md` (Audience line, every claim verified against code, no history wording, one Mermaid flowchart <= ~10 nodes with `Source:` line, relative links, folder README lists the page).

## Architecture
```python
# usage/allowance.py
def charge_counted(charge: dict | None) -> bool      # pure: charge.state == "held"; used by cancel, status
def refund_applies(failure) -> bool                  # category rule (R2)
def interview_refundable(data, now, threshold_s) -> bool

class Usage:
    @classmethod
    def session(cls, db, txn, uid, ref, doc: dict) -> "Usage"      # no reads
    @classmethod
    def interview(cls, db, txn, uid, ref, doc: dict) -> "Usage"    # doc already backfilled; no reads
    @property
    def counted(self) -> bool    # session: charge_counted(doc["charge"]); interview: charged and not refunded
    def charge(self, units: int = 1, *, defaults: LimitDefaults) -> bool
    def refund(self, error=None, *, refundable: bool = True) -> bool

# usage/slots.py
def open_interview_exists(db, txn, uid) -> bool
```
**charge** (cap checked only here): reads user doc (overrides) + usage doc of the month, then writes. Session: month = `charge.month` if held else current UTC month; takes `units`; returns False, nothing read or written, when linked to an interview or a held charge already exists (charge happens once, at submit; no top-up); over cap raises 429 `monthly_cap_reached`. Interview: month = `doc["reservation_month"]`; over cap raises 429 `interview_cap_reached` (same body `start_interview` returns today; the mapping moves into `charge`; `create_interview_reserved` returns `"ok" | "open_exists"`). Writes keep `uid`/`month` merge so a missing usage doc is created.
**refund**: session refunds a `held` charge when `refundable and (error is None or refund_applies(error))`; `error=None` = always (upload file-check discard). Interview refunds when `refundable` and not already refunded. Reads usage doc of the charge's month, decrements with `max(0, …)` (merge-write `uid`/`month`), marks `refunded`. Returns True only when this call refunded; False writes and reads nothing. Updates the in-memory doc so `.counted` is right afterwards (also after a no-op).

Before/after, `transition_session` failed write:
```python
# before (2 reads + 7-arg call)
fail_ref, fail_usage = usage_charge.read_failure_charge(db, txn, uid, session_data)
counted = usage_charge.settle_failure_charge(txn, sref, session_data, fail_ref, fail_usage, err)
# after
usage = Usage.session(db, txn, uid, sref, session_data)
usage.refund(err)
counted = usage.counted
```

Call-site map:
| Site | Call | Why |
|---|---|---|
| `transition_session` submit | `.charge(n_runs, defaults=)` | Pipeline start: cap gate before paid STT/LLM |
| `transition_session` failed write | `.refund(err)`; `.counted` | Validate/transcribe failure |
| `fail_run_attempt` (`pipeline/run.py`) | `.refund(err, refundable=run not done)`; `.counted` | Run failure |
| `fail_stale_session` (`sessions/sweep.py`) | `.refund(err, refundable=no run done)`; `.counted` | Stuck session |
| `discard_failed_upload` (`sessions/deletion.py`) | `.refund()` | Rejected file costs nothing |
| `cancel_session` | `charge_counted(charge)` | Cancel keeps the unit; records `counted` |
| `create_interview_reserved` | `slots.open_interview_exists`, then `.charge(defaults=)` | One open interview; unit at create |
| `transition_interview` | `.refund(refundable=interview_refundable(...))` | Short interview refunds |

The three failure writers are alternative racing paths (worker failure in validate/transcribe, run failure, stale sweep); `charge.state` makes only the first commit refund.

`usage.md` outline (Audience line first): pipeline model (take at submit → held → refund or kept) - caps and `limits.{eval,interview}.month` override - refund rule by error category (table) - cancel/delete keep the unit - failed is terminal, upload again - interviews (unit at create, short-interview refund, one open at a time) - guarantees (same txn as state change; refund once) - call-site map - Mermaid flowchart + `Source:` - where to change what.

## Decisions
| # | Decision | Choice | Why |
|---|---|---|---|
| D1 | Shape | `Usage` class, lazy reads inside `charge`/`refund` | 1-3 line callers; no extra reads on paths that never touch usage |
| D2 | Kinds | One class, two constructors | Shared month/cap/refund logic |
| D3 | Package | Keep `usage/` | No churn |
| D4 | Caps | Passed only to `charge` | Refunds never check caps |
| D5 | Refund decision | In usage, per error code from the `ErrorCode` registry `.refund` (only `no_speech` keeps the unit; unknown codes keep it). Later owner decision 2026-12-09; was: from error category (`KIND_BY_CODE`), new codes refund by default | One place; one registry |
| D6 | `refund()` | Returns bool (this call refunded); `.counted` after | Owner |
| D7 | Cancel/delete after submit | Keep the unit | Owner (SP04) |
| D8 | Concurrent-run limit | Deleted entirely; SP05 (run queue, PR #209) scrapped, no queue / `queued` state | Owner: not needed at this scale; removes a second lifecycle |
| D9 | One open interview | Kept, `usage/slots.py` | Owner: each live interview costs money |
| D10 | Interview over cap | `charge` raises 429 like sessions | One behavior; tests may change (owner) |
| D11 | Old module | Deleted, no shims | No legacy |
| D12 | In-txn sync, not async consumer | In-transaction | Cap must block before paid work; atomic with state |
| D13 | Session retry | Removed (`POST /retry`, `retry_step`, retry policy, re-charge, web Retry). Failed is terminal; user uploads again = new submit, new unit. Refund is the final step | Owner 2026-12-09: one start, one end for usage; no restart after refund |
| D14 | Manual start | Removed (`POST /runs`, Start button, manual-run policy, top-up). First run always auto-starts; charge once at submit (and interview create) | Owner 2026-12-09: with no concurrency limit and no retry there is nothing to hold or start by hand |
| D15 | Cancel | Unchanged: keeps the unit, records counted | Owner |
| D16 | Removed stored fields (`active_runs`, `retry_count`) | Left inert, no migration | Owner |

## Risks / Open Questions
- [RESOLVED: owner] Cancel keeps the unit; refund rule by error category (superseded 2026-12-09: per error code via registry `.refund`, see R2); concurrency counter removed; one open interview kept; tests may change.
- SP05 scrapped, PR #209 closed (see header). SP07/SP08 were planned on top of SP05; they now rebase on 04 (this branch). Note only, not edited here.
- Existing `users/*.active_runs` values remain inert in Firestore.
- [DEFERRED] Rename stored `runs` field; ledger doc.

## Acceptance Criteria
- `usage/charge.py` absent; `git grep "usage.charge\|usage_charge"` → 0 outside agent_files.
- `git grep "usage_month" onolys/api/src` hits only `usage/` and `utils/paths.py`; no usage-doc reads/writes outside `usage/`.
- `git grep -E "retry_session|retry_step|retry_allowed|retry_max|RetryStarted|retrySession|retries_left|MAX_SESSION_RETRIES|RETRY_STEP_STATES|coding_retry|RetryButton|/retry\b"` and `git grep -E "MANUAL_RUN_STATES|RunStarted|startRun|first_run_held|/sessions/\{id\}/runs\"` (POST) → 0 outside agent_files (engine `RunRequest`, eval `startRun`, `upload_retry`, worker `RetryableError`/`retry_count=` task arg excluded by name); `POST /sessions/{id}/retry` and `POST /sessions/{id}/runs` absent from OpenAPI and `public-api.md`.
- `git grep -E "active_runs|max_active|concurrent_runs|decide_start|release_run_slot|release_run_in_transaction|reconcile_active_runs|HELD_ERROR_CODE|CONCURRENT_MESSAGE|ACTIVE_SCAN_ID"` → 0 outside agent_files.
- Every call site in the map uses `Usage`, `charge_counted` or `slots.open_interview_exists`; `refund_applies`, `interview_refundable` live in `usage/allowance.py`; `invalid_run_snapshot` private in `pipeline/run.py`.
- `tests/usage/test_allowance.py` covers: charge ok / 429 / idempotent (second charge on a held session is a no-op, no top-up) / interview-linked no-op; refund True/False (already refunded, no charge, `no_speech` kept, `speakers_not_separated` refunded, unknown code refunded, `refundable=False`, `error=None` always); refund on prior-month doc; `.counted` after refund and after no-op; interview charge 429 `interview_cap_reached`; interview refund once, missing usage doc created, `max(0)` clamp; no reads at construction.
- `tests/usage/test_slots.py`: `open_interview_exists` (open / ended / other user).
- Docs per R9; OpenAPI regenerated (`concurrent_runs` gone); typecheck/lint clean; CI green.
