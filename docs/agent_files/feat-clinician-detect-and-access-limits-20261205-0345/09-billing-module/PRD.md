---
status: draft
summary: One billing/ package with a Billing facade bound to a transaction; every charge/refund call site (upload units and AI interviews) becomes 1-3 lines; run-slot release moves to pipeline/slots.py; usage/ deleted; new billing.md concept doc
date: 2026-12-09
---
# PRD: Billing module

**Repo/branch:** onolys, `feat/cdal-04-monthly-caps` (PR #208, same branch, not a follow-up)
**Depends on:** SP04 (`../04-monthly-caps/PRD.md`), same branch. Behavior unchanged; this is a structural refactor on top of it.
**Owns:**
- API new: `onolys_api/billing/{__init__,facade,charge,limits,docs}.py`, `pipeline/slots.py`.
- API deleted: whole `onolys_api/usage/` package (`__init__`, `charge`, `limits`, `docs`).
- API call sites: `sessions/{lifecycle,sweep,deletion,publication,inputs}.py`, `pipeline/{reservations,start,run}.py`, `voice/{service,docs}.py`, `audio/uploads.py`, `auth/deps.py`, `routes/usage.py`.
- Tests moved/updated (import paths only): `tests/usage/*` (6, becomes `tests/billing/`) + 24 others `[verified: git grep -ln "onolys_api.usage\|usage.(charge|limits|docs)" onolys scripts → 30 test files, 0 under scripts]`: `audio/test_upload_failure`, `auth/test_deps`, `pipeline/test_{first_run,real_flow,retry,run,run_input_snapshot,start_run}`, `routes/test_{transcript,usage,voice,voice_websocket}`, `sessions/test_{alive,atomicity,cancel_logging,cancel_session,cross_instance,feature_transaction_errors,interview_link,publication,stale,sweep,sweep_fairness}`, `voice/test_service`. New: `tests/billing/test_facade.py`.
- Docs: new `docs/onolys/concepts/billing.md`; `docs/onolys/concepts/{README,session-lifecycle}.md`, `docs/README.md` (concepts list L54-60), `docs/architecture.md` (L9, L35).

## TL;DR
Billing rules already sit in `usage/charge.py` + `usage/limits.py`, but each caller does its own Firestore plumbing (read usage doc, user doc, month, then a ~10-arg `charge_in_transaction`), and interviews bypass charge.py. Add one `billing/` package whose `Billing` object is bound to the caller's transaction: it does every read up front, then the caller does its state change, then one call charges or refunds. A future billing change edits `billing/` only.

## Problem
Owner review of PR #208: charging should be one module; the diff touched too many files; a pricing change must not ripple. Today `[verified: git grep -c "usage_charge\.\|charge_in_transaction\|charge_counted" → reservations 6, lifecycle 7, run 4, sweep 3, publication 1]`; `paths.usage_month` is called from `voice/service.py:182,235` outside charge code `[verified: git grep "usage_month" src → voice/service.py x2]`; the interview refund rule (`interview_refundable`) lives in `voice/docs.py`; slot release (concurrency, not billing) lives in `usage/charge.py`.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| One package owns every usage-doc read/write, cap check, refund rule | Any behavior, field, code or transaction change |
| Call sites are 1-3 lines, no usage-doc/month/user plumbing | Async/event billing, ledger doc, new collections |
| Upload units and interviews share one facade | Changing `GET /usage` URL or shape |
| Slot release separated from billing | Touching SP05 files (note only) |
| `billing.md` is the single explanation; other docs link | Renaming stored `runs` field (SP04 D-deferred) |

## Requirements
**R1 Package.** `billing/charge.py` keeps `charge_in_transaction`, `refund_in_transaction`, `charge_counted`, `refund_applies`, `charge_month`; adds the interview equivalents and `interview_refundable` (from `voice/docs.py`). `billing/limits.py` = old `usage/limits.py`; `billing/docs.py` = old `usage/docs.py` (`UserDoc`, `UsageDoc`, `get_user`, `ensure_user`, `get_usage_month`). `usage/` deleted; no shims.
**R2 Facade.** `Billing` (below) is the only thing call sites import for charge/refund/counted. Raw helpers (`read_*`, `*_in_transaction`) become private to `billing/`.
**R3 Interviews.** `create_interview_reserved` and `transition_interview` call `Billing`; `reservation_month` backfill stays in `voice/docs.py` (data-shape, not billing) and `Billing.for_interview` takes the already-backfilled dict.
**R4 Slots.** `release_run_in_transaction`, `release_run_slot` move unchanged to `pipeline/slots.py`. `invalid_run_snapshot` has one caller, `pipeline/run.py:68` `[verified: git grep invalid_run_snapshot src → run.py:68 only]`, validates `RunDoc` pinned inputs (a run concern): it moves into `pipeline/run.py` as a private helper, not `slots.py`.
**R5 Unchanged:** Firestore fields, idempotency keys (`charge.state`; interview state change), 429 codes (`monthly_cap_reached`, `interview_cap_reached`), one transaction per state change.
**R6 Imports.** Existing tests change import paths only; assertions untouched.
**R7 Docs.** New `billing.md`; shrink `session-lifecycle.md` "Monthly charge" and `architecture.md` L9/L35 to links; register in `concepts/README.md` and `docs/README.md` (hand-maintained lists, no nav generator found `[verified: git grep concepts/ docs/README.md → manual bullets; no mkdocs.yml]`).

## Architecture
```python
class Billing:
    @classmethod
    def for_session(cls, db, txn, uid, session: dict, defaults: LimitDefaults) -> "Billing": ...
        # reads (all, now): user doc; usage doc of charge.month if held else current month
    @classmethod
    def for_interview(cls, db, txn, uid, interview: dict, defaults) -> "Billing": ...
        # reads: user doc, usage doc of reservation_month (create: current month)
    counted: bool                                   # charge_counted(session.charge)
    def charge(self, txn, units: int) -> bool       # cap check + usage += + session.charge=held; 429 if over
    def refund(self, txn, error, *, refundable=True) -> bool  # returns still-counted (failures)
    def settle_interview(self, txn, now, threshold_s) -> bool # interview_refundable + decrement
```
Writes happen only in `charge`/`refund`/`settle_interview`; loader does all reads, so "all reads before writes" holds as long as the caller loads first (documented in the docstring; a unit test asserts no write before the call).

Before/after, `transition_session` failed-write (today 6 lines + 2 reads):
```python
# before
fail_ref, fail_usage = usage_charge.read_failure_charge(db, txn, uid, session_data)
counted = usage_charge.settle_failure_charge(txn, sref, session_data, fail_ref, fail_usage, err)
# after (Billing loaded with the other reads)
bill = Billing.for_session(db, txn, uid, session_data, defaults)   # top, with other reads
counted = bill.refund(txn, err)                                    # at the write
```
`read_failure_charge` runs after `plan()`; plan is pure (returns field dicts, no txn writes) `[verified: lifecycle.py:59-115]`, so loading it before `plan()` with the other reads is equivalent.

Module layout:
```
billing/  facade.py (Billing)  charge.py (rules+writes, private)  limits.py  docs.py
pipeline/slots.py   (active_runs release; no usage)
```
Call-site map (what each does with `Billing`):
| Site | Call | Why |
|---|---|---|
| `transition_session` submit | `.charge(n_runs)` | Cap gate at pipeline entry, before paid STT/LLM |
| `transition_session` failed write | `.refund(err)` | Worker failed in validate/transcribe |
| `fail_run_attempt` | `.refund(err, refundable=run not done)` + `slots` | Run failed |
| `fail_stale_session` | `.refund(...)` + `slots` | Stuck-session sweep |
| `start_run` retry / manual top-up | `.charge(units)` | Retry out of `failed` (SP04 R6) |
| `discard_failed_upload` | `.refund(...)` | File-check reject costs nothing |
| `create_interview_reserved` | `.charge(1)` interview | Interview unit at create |
| `transition_interview` | `.settle_interview(...)` | Short interview refunds |
| cancel, publication, deletion, `start._compensate` | `slots` only; `.counted` read | No charge change |

The three failure writers are alternative, possibly racing, never sequential: a task failing in validate/transcribe goes through `transition_session`; a failing run goes through `fail_run_attempt`; a session stuck with no live worker is failed by the sweep (`fail_stale_session`). `charge.state` makes whichever commits first the only one that refunds.

`billing.md` outline: what is charged and when (submit gate, interview at create) · month window, caps, `limits.{eval,interview}.month` override · refund table (SP04 R5 + interview) · guarantees · call-site map · where to change what.

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| D1 | Shape | Facade class bound to a txn, load-then-write | Free functions with more helpers; context manager | Hides read ordering; one object, 1-3 line callers |
| D2 | Kinds | One `Billing`, two loaders (session, interview) | Two classes | Shared user/usage/month/cap logic |
| D3 | `invalid_run_snapshot` | `pipeline/run.py` private | `slots.py`; billing | Only caller is run.py; validates `RunDoc`, not slots or money |
| D4 | Slots | `pipeline/slots.py` | Stay in billing | Concurrency, never touches usage |
| D5 | Sync in-txn facade, not an async billing consumer | In-transaction | Event/queue consumer that charges after the fact | Cap must block at submit before paid STT/LLM (a post-hoc consumer cannot refuse); atomic with state change (a crash between state and charge leaks or double-bills); cap race is solved by Firestore txn retry, async would need its own locking |
| D6 | Package name | `billing/` | keep `usage/` | `usage` is the stored counter; the module is the billing rules |
| D7 | Delete old | No shims | Re-export | Project rule: no legacy |

## Risks / Open Questions
- [RESOLVED: loader-before-plan is safe, plan() is pure] Verified above for `transition_session`.
- Cross-PR: SP05 (`05-run-queue/PRD.md` "Interfaces") names `usage/charge.release_run_slot`/`release_run_in_transaction` and `charge_in_transaction`; after this lands SP05 must use `pipeline/slots.py` for release and `billing.Billing.charge` for the queued-retry re-charge. [RESOLVED: SP05 rebases on 04; its PRD not edited here]
- [RESOLVED: `reservation_month` backfill stays in voice/docs.py] Pre-Task-7 data shape.
- [OPEN] Should `Billing.refund` return still-counted (current `settle_failure_charge` semantics) or refunded? Default: still-counted, matches stored `error.counted`.
- [OPEN] Interview `.charge` needs the open-trial query in the same txn; default: caller keeps that query, `Billing` only does usage.
- [DEFERRED] Rename `runs` stored field; ledger/audit doc.

## Acceptance Criteria
- `git grep "onolys_api.usage" onolys scripts` → 0; `onolys/api/src/onolys_api/usage/` absent.
- `git grep "usage_month" onolys/api/src` hits only `billing/` and `utils/paths.py`; no raw usage-doc reads/writes outside `billing/`.
- Every call site in the map uses `Billing` (or `slots`); no `charge_in_transaction`/`read_*_charge` import outside `billing/`.
- `release_run_*` live in `pipeline/slots.py`; `invalid_run_snapshot` in `pipeline/run.py`.
- Existing tests pass with import-path-only diffs; new `tests/billing/test_facade.py` covers: charge ok/429/idempotent repeat, interview-linked no charge, refund once, refund on prior-month doc, `counted`, interview settle once, no write before loader returns.
- `billing.md` exists; linked from `concepts/README.md` and `docs/README.md`; `session-lifecycle.md` and `architecture.md` only link to it.
- `GET /usage` OpenAPI diff empty; typecheck/lint clean; CI green.
