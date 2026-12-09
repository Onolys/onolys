---
status: approved
summary: Restructure onolys_api/usage/ into limits, allowance (Usage class bound to a transaction: all charge/refund call sites become 1-3 lines, uploads and interviews), slots (concurrent runs + one open interview), docs; delete usage/charge.py; new concepts/usage.md
date: 2026-12-09
---
# PRD: Usage module

**Repo/branch:** onolys, `feat/cdal-04-monthly-caps` (PR #208, same branch, not a follow-up)
**Depends on:** SP04 (`../04-monthly-caps/PRD.md`), same branch. Behavior unchanged; this is a structural refactor on top of it.
**Owns:**
- API package `onolys_api/usage/` (name kept): `limits.py` (stays, loses `decide_start`), `docs.py` (unchanged), new `allowance.py`, new `slots.py`, `charge.py` deleted.
- API call sites: `sessions/{lifecycle,sweep,deletion,publication}.py`, `pipeline/{reservations,start,run}.py`, `voice/{service,docs}.py`. Import-path-only: `audio/uploads.py`, `sessions/inputs.py`, `auth/deps.py`, `routes/usage.py`.
- Tests: `tests/usage/*` (6 files) stay in place + other test files importing `onolys_api.usage.*` `[verified: git grep -ln "onolys_api.usage\|usage.charge\|usage import" -- onolys/api/tests scripts → 30 files, 0 under scripts]`: import paths only. New: `tests/usage/test_allowance.py`, `tests/usage/test_slots.py`.
- Docs: new `docs/onolys/concepts/usage.md`; `docs/onolys/concepts/{README,session-lifecycle}.md`, `docs/README.md` (concepts list L54-61), `docs/architecture.md` (L9, L35).

## TL;DR
Usage rules already sit in `usage/charge.py` + `usage/limits.py`, but each caller does its own Firestore plumbing (read usage doc, user doc, month, then a ~10-arg `charge_in_transaction`), interviews bypass `charge.py` (inline usage-doc writes in `voice/service.py`), and "can the user start now" checks are scattered. Split the package by job: `limits.py` (caps), `allowance.py` (the monthly counter, one `Usage` object bound to the caller's transaction: load, do the state change, then charge or refund), `slots.py` (concurrent runs and the one open interview). Same package name, same behavior.

## Problem
Owner review of PR #208: charging should live in one place; the diff touched too many files. Today `[verified: git grep -c "usage_charge\.\|charge_in_transaction\|charge_counted" -- onolys/api/src → reservations 6, lifecycle 7, run 4, sweep 3, publication 1]`; `paths.usage_month` is called from `voice/service.py:182,235` outside the usage package; the interview refund rule `interview_refundable` lives in `voice/docs.py:84`; slot release (concurrency, not allowance) lives in `usage/charge.py:27,39`; `decide_start` (the start-time max-active check) lives in `usage/limits.py:91`, called from `pipeline/reservations.py:113`; the one-open-interview check is an inline query in `voice/service.py:184-188,194` `create_interview_reserved`.

## Goals / Non-Goals
| Goals | Non-Goals |
|---|---|
| One module owns every usage-doc read/write and refund rule (`allowance.py`) | Any behavior, field, code or transaction change |
| Call sites are 1-3 lines, no usage-doc/month/user plumbing | Async/event consumer, ledger doc, new collections |
| Uploads and interviews share one `Usage` class | Changing `GET /usage` URL or shape |
| One module answers "can the user start now" (`slots.py`) | Touching SP05 files (note only) |
| `usage.md` is the single explanation; other docs link | Renaming the stored `runs` field (SP04 deferred) |

## Requirements
**R1 Layout.** `usage/limits.py`: caps, UTC month window, per-user overrides, `usage_view` (stays; `decide_start` and `_at_active_limit` move to `slots.py`). `usage/allowance.py`: `Usage` class (below) + refund rule functions `refund_applies` (from `usage/charge.py`) and `interview_refundable` (from `voice/docs.py`); raw helpers (`charge_month`, `read_*`, `*_in_transaction`) private. `usage/slots.py`: see R4. `usage/docs.py` unchanged. `usage/charge.py` deleted, no shims.
**R2 Class.** `Usage` is the only thing call sites import for charge/refund/counted (API below).
**R3 Interviews.** `create_interview_reserved` and `transition_interview` use `Usage.for_interview` (usage-doc reads/writes and `paths.usage_month` removed from `voice/service.py`). `reservation_month` backfill (`backfill_reservation_month`) stays in `voice/docs.py` (data shape); the loader takes the already-backfilled dict. `interview_refundable` moves to `allowance.py`; `voice/service.py` imports it from there.
**R4 Slots.** `usage/slots.py` holds: `release_run_in_transaction`, `release_run_slot` (moved unchanged from `charge.py`), `decide_start` + `_at_active_limit` (moved from `limits.py`; `reservations.py` imports it from `slots`), and `open_interview_exists(db, txn, uid) -> bool` (the `INTERVIEW_OPEN_STATES` query from `create_interview_reserved`). Callers call `usage.slots`; no inline interview query remains in `voice/service.py`. The interview code calls it at the same point: first in the transaction, before the user/usage reads, returning `"open_exists"` as today.
**R5 `invalid_run_snapshot`** (one caller, `pipeline/run.py:68` `[verified: git grep invalid_run_snapshot -- onolys/api/src → run.py:68 only]`) becomes a private helper in `pipeline/run.py` (it validates `RunDoc` pinned inputs, a run concern).
**R6 `GET /usage`:** URL and response shape unchanged; `routes/usage.py` keeps calling `usage.limits.usage_view` (no change expected; only an import path if one moves).
**R7 Unchanged:** Firestore fields, idempotency keys (`charge.state`; interview state change), 429 codes (`monthly_cap_reached`, `interview_cap_reached`), one transaction per state change, stored `error.counted` meaning.
**R8 Tests:** existing tests change import paths only, assertions untouched (`test_limits.py::test_decide_start_*` imports `decide_start` from `usage.slots`).
**R9 Docs:** new `usage.md` (below); shrink `session-lifecycle.md` "Monthly charge" (L58-60) and `architecture.md` L9/L35 to links; register in `concepts/README.md` (table) and `docs/README.md` (hand-maintained bullets, no nav generator `[verified: no mkdocs.yml; docs/README.md L54-61 manual list]`). Apply `docs/rules/docs-rules.md`: Audience line (5), verify every claim against code (2), no history wording (3), Mermaid flowchart <= ~10 nodes with a `Source:` line right after (6, 10), relative links checked by CI (8), same-PR docs (9), folder README lists the page (7).

## Architecture
```python
# usage/allowance.py
class Usage:
    @classmethod
    def for_session(cls, db, txn, uid, session_ref, session: dict, defaults: LimitDefaults) -> "Usage": ...
        # ALL reads, now: user doc; usage doc of the charge's month (held charge keeps its own month, else current)
    @classmethod
    def for_interview(cls, db, txn, uid, interview_ref, interview: dict, defaults) -> "Usage": ...
        # reads: user doc, usage doc of interview["reservation_month"] (already backfilled)
    @property
    def counted(self) -> bool                         # session: charge.state == "held"; interview: charged and not refunded
    def charge(self, txn, units: int = 1) -> bool     # cap check, usage += units, session.charge = held; 429 if over
    def refund(self, txn, error=None, *, refundable: bool = True) -> bool

# usage/slots.py
def release_run_in_transaction(txn, run_ref, run, user_ref, user) -> bool
def release_run_slot(db, uid, sid, run_id) -> bool
def decide_start(user, max_active) -> Literal["ok", "concurrent"]
def open_interview_exists(db, txn, uid) -> bool
```
Rules: loaders do every read (incl. the usage doc); writes happen only in `charge`/`refund`, so "all reads before writes" holds when the caller loads first (documented in the docstring; a unit test asserts no write before `charge`/`refund`). `charge` returns False with nothing written when a held charge already covers `units` or the session is linked to an interview (never charged); for interviews it raises 429 `interview_cap_reached` (the mapping now in `start_interview` moves into `charge`; same HTTP body). `refund(txn, error, refundable=...)`: for sessions applies `refund_applies(error)` and `refundable`; for interviews `error` is None and the caller passes `refundable=interview_refundable(data, now, threshold_s)` (caller stores the result in `data["refunded"]`).

**`refund` returns `bool`:** True = this call refunded the unit; False = nothing changed (already refunded, no charge, the rule keeps the charge e.g. `no_speech`, or `refundable=False`). Callers needing "still counted" read `.counted` after (it reflects the refund). Stored `error.counted` semantics unchanged.

Before/after, `transition_session` failed-write (today 2 reads + a 7-arg call):
```python
# before
fail_ref, fail_usage = usage_charge.read_failure_charge(db, txn, uid, session_data)
counted = usage_charge.settle_failure_charge(txn, sref, session_data, fail_ref, fail_usage, err)
# after (Usage loaded with the other reads, before plan())
usage = Usage.for_session(db, txn, uid, sref, session_data, defaults)
usage.refund(txn, err)
counted = usage.counted
```
`read_failure_charge` runs after `plan()` today; plan is pure (returns field dicts, no txn writes) `[verified: lifecycle.py:59-115]`, so loading before `plan()` with the other reads is equivalent.

Module layout:
```
usage/  limits.py (caps, month, overrides, usage_view)   allowance.py (Usage, refund rules)
        slots.py (run slots, open interview)             docs.py (UserDoc, UsageDoc, getters)
pipeline/run.py  (private invalid_run_snapshot)
```
Call-site map:
| Site | Call | Why |
|---|---|---|
| `transition_session` submit | `.charge(n_runs)` | Cap gate at pipeline entry, before paid STT/LLM |
| `transition_session` failed write | `.refund(err)`, `.counted` | Worker failed in validate/transcribe |
| `fail_run_attempt` (`pipeline/run.py`) | `.refund(err, refundable=run not done)` + `slots.release_run_in_transaction` | Run failed |
| `fail_stale_session` (`sessions/sweep.py`) | `.refund(...)` + `slots.release_run_in_transaction` | Stuck-session sweep |
| `start_run` retry / manual top-up (`pipeline/reservations.py`) | `.charge(units)`; `slots.decide_start` | Retry out of `failed` (SP04); slot check at start |
| `discard_failed_upload` (`sessions/deletion.py`) | `.refund(...)`; `slots.release_run_slot` | File-check reject costs nothing |
| `create_interview_reserved` | `slots.open_interview_exists`, then `.charge(1)` | One open interview; interview unit at create |
| `transition_interview` | `.refund(refundable=interview_refundable(...))` | Short interview refunds |
| cancel (`lifecycle`), publication, `start._compensate` | `slots` only; `.counted` read | No charge change |

The three failure writers are alternative, possibly racing paths, never sequential steps: a task failing in validate/transcribe goes through `transition_session`; a failing run goes through `fail_run_attempt`; a session stuck with no live worker is failed by the sweep (`fail_stale_session`). `charge.state` makes whichever commits first the only one that refunds.

`usage.md` outline (Audience line first): what is charged and when (submit gate before paid STT/LLM; interview at create) - monthly allowance, caps, `limits.{eval,interview}.month` per-user override - refund rule table (SP04 R5 + interview) - slots (concurrent runs, one open interview) with the table below - guarantees (same transaction as the state change; refund once via `charge.state` / the interview state change) - call-site map (incl. why the 3 failure writers are alternative racing paths) - relation to the session pipeline (one Mermaid flowchart, `Source:` line) - where to change what.

| | Allowance (monthly) | Slots (concurrent) |
|---|---|---|
| What it counts | Units used this UTC month | Runs active now; interviews open now |
| Taken | At submit / interview create | At run start; interview create |
| Given back | Only on our failure (refund rule) | Always, when the work ends (done, failed, cancelled, deleted, swept) |
| Over the limit | 429 `monthly_cap_reached` / `interview_cap_reached` | Run waits (SP05) / 409 `conflict` for a second interview |
| Code | `usage/allowance.py` | `usage/slots.py` |

## Decisions
| # | Decision | Choice | Alternatives | Why |
|---|---|---|---|---|
| D1 | Shape | `Usage` class bound to a txn, load-then-write | Free functions with more helpers; context manager | Hides read ordering; 1-3 line callers |
| D2 | Kinds | One `Usage`, two loaders (session, interview) | Two classes | Shared user/usage/month/cap logic |
| D3 | Package name | Keep `usage/` | Rename (e.g. `billing/`) | Usage = the data/allowance the user sees (`GET /usage`); a rename is churn with no behavior change |
| D4 | Split | `limits` (caps), `allowance` (counter), `slots` (can start now), `docs` | One big module | One job per file |
| D5 | Sync in-txn `Usage`, not an async consumer | In-transaction | Event/queue consumer charging after the fact | Cap must block at submit before paid STT/LLM (a post-hoc consumer cannot refuse); atomic with the state change (a crash between state and charge leaks or double-counts); cap race is solved by Firestore txn retry, async would need its own locking |
| D6 | `refund()` return | `bool`: True = this call refunded | Return still-counted | Clear success signal; "still counted" is `.counted` after |
| D7 | Open-interview check | `usage.slots.open_interview_exists`, called at the same point | Inline query; fold into `Usage` | Slot concern, not allowance; flow unchanged |
| D8 | `invalid_run_snapshot` | Private in `pipeline/run.py` | `slots.py` | Only caller is run.py; validates `RunDoc`, not slots |
| D9 | `GET /usage` | Unchanged; route uses `usage.limits.usage_view` | Move/rename | No behavior change |
| D10 | Old module | `usage/charge.py` deleted, no shims | Re-export | Project rule: no legacy |
| D11 | Money | Billing (money) is out of scope; not designed | n/a | Owner decision |

## Risks / Open Questions
- [RESOLVED: loader-before-plan is safe, plan() is pure] Verified above for `transition_session`.
- [RESOLVED: owner - `refund()` returns bool (True = this call refunded); callers read `.counted`] Was open.
- [RESOLVED: owner - open-interview check stays at the same point, calls `usage.slots`] Was open.
- [RESOLVED: `reservation_month` backfill stays in voice/docs.py] Pre-Task-7 data shape.
- Cross-PR: SP05 (`05-run-queue/PRD.md` "Interfaces") names `usage/charge.release_run_slot`/`release_run_in_transaction` and `charge_in_transaction`; after this lands SP05 must call `usage.slots` for release and auto-start and `Usage.charge` for the queued-retry re-charge instead of `usage/charge.*`. [RESOLVED: SP05 rebases on 04; its PRD not edited here]
- [DEFERRED] Rename the `runs` stored field; ledger/audit doc.

## Acceptance Criteria
- `onolys/api/src/onolys_api/usage/charge.py` absent; `git grep "usage.charge\|usage import charge\|usage_charge" onolys scripts` → 0.
- `git grep "usage_month" onolys/api/src` hits only `usage/` and `utils/paths.py`; no raw usage-doc reads/writes outside `usage/`.
- Every call site in the map uses `Usage` or `usage.slots`; no inline interview open-state query in `voice/service.py`; `interview_refundable` and `refund_applies` live in `usage/allowance.py`; `decide_start` in `usage/slots.py`; `invalid_run_snapshot` private in `pipeline/run.py`.
- Existing tests pass with import-path-only diffs; new `tests/usage/test_allowance.py` covers: charge ok/429/idempotent repeat, interview-linked no charge, refund once, refund returns True/False cases (already refunded, no charge, `no_speech` kept, `refundable=False`), refund on prior-month doc, `counted`, interview charge 429, interview refund once, no write before `charge`/`refund`; new `tests/usage/test_slots.py` covers: release idempotent, `decide_start`, `open_interview_exists` (open/ended/other user).
- `usage.md` exists; linked from `concepts/README.md` and `docs/README.md`; `session-lifecycle.md` and `architecture.md` only link to it; docs rules checked.
- `GET /usage` OpenAPI diff empty; typecheck/lint clean; CI green.
