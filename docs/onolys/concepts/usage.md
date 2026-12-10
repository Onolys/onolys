# Usage

Audience: contributors and coding agents.

Each user has a monthly allowance of coding sessions and practice interviews. Example: with the default of 10 coding sessions, a user who submits a recording sees 9 left, and gets the unit back if the pipeline fails, unless the failure code keeps it (`no_speech`). One module, `usage/allowance.py`, takes and returns every unit. This page is the single explanation of that rule.

## The pipeline model

1. **Take at submit.** A session takes its `n_runs` units (1 to 5, default 1) when its input is submitted: audio upload completed (`POST /v1/sessions/{id}/audio/complete`) or transcript saved (`PUT /v1/sessions/{id}/transcript`). The cap is checked here and nowhere else. The session then holds `charge = {month, units, state: "held"}`.
2. **Held.** Validation, transcription, the run and the report never read usage or check the cap.
3. **Refund or kept.** A refund gives the units back to the month they were taken from and sets `charge.state = "refunded"`. Otherwise the unit stays used: the report was delivered, the user cancelled or deleted, or the failure's code keeps the unit (`no_speech`, or a code not in the registry).

The first run starts by itself once the transcript, clinician and change goal are ready. There is no manual start, no retry and no limit on runs in flight: a user can have any number of sessions processing at once.

A session charges once. A second submit finds a `held` charge and does nothing, so there is no top-up. A session linked to a practice interview (`interview_id`) is never charged: the interview's own unit covers it.

```mermaid
flowchart TD
    Submit["Submit: audio complete or transcript saved"]
    Cap["429 monthly_cap_reached, nothing written"]
    Held["charge = held"]
    Kept["Unit stays used"]
    Refunded["charge = refunded"]

    Submit -->|"over the cap"| Cap
    Submit -->|"under the cap: take n_runs units"| Held
    Held -->|"report published"| Kept
    Held -->|"user cancels or deletes"| Kept
    Held -->|"no_speech, or a code not in the registry"| Kept
    Held -->|"any other failure, stale sweep, queue failure"| Refunded
    Held -->|"upload file check rejects the file"| Refunded
```
Source: [`Usage` and the refund rule](../../../onolys/api/src/onolys_api/usage/allowance.py), [error code registry](../../../onolys/api/src/onolys_api/utils/error_codes.py), [cap rule](../../../onolys/api/src/onolys_api/usage/limits.py), [submit and failure transaction](../../../onolys/api/src/onolys_api/sessions/lifecycle.py), [upload discard](../../../onolys/api/src/onolys_api/sessions/deletion.py), [run failure](../../../onolys/api/src/onolys_api/pipeline/run.py), [sweep](../../../onolys/api/src/onolys_api/sessions/sweep.py).

## Caps

The cap is per user, per UTC month, and separate for coding sessions (`eval`) and practice interviews (`interview`). Defaults are `SESSION_CAP_MONTH` (10) and `AI_CAP_MONTH` (5). A user document overrides either with `users/{uid}.limits.eval.month` or `users/{uid}.limits.interview.month`. A malformed override (not a whole number, a boolean, negative) is ignored with a warning and the default applies. A charge is allowed when `used + units <= cap`. `GET /v1/usage` reports `used`, `cap` and `resets_at` (the 1st of next month, 00:00 UTC) for each kind. [Cap rule](../../../onolys/api/src/onolys_api/usage/limits.py) · [Defaults](../../../onolys/api/src/onolys_api/utils/config.py) · [Configuration](../reference/configuration.md)

Over the cap, the submit answers `429 monthly_cap_reached` and writes nothing. Creating an interview over its cap answers `429 interview_cap_reached`. Both bodies carry `period: "month"`. [Public API](../reference/public-api.md#monthly-allowance)

## Refund rule

The rule is per error code. Whoever fails the session passes the stored failure to `refund_applies`, which looks its code up in the `ErrorCode` registry and returns that member's `refund` flag. A code that is not in the registry (unknown or missing) keeps the unit. [Error codes](../reference/error-codes.md) lists every code with its refund.

| Failure code | Unit |
| --- | --- |
| `no_speech` | Kept |
| A code not in the registry | Kept |
| Every other code a session can fail with, for example `upstream_unavailable`, `deadline_exceeded`, `internal_error`, `output_invalid`, `transcription_failed`, `speakers_not_separated`, `session_too_long`, `invalid_coded_span`, `invalid_parameters`, `provider_credits_exhausted` | Refunded |

Two cases do not go through the code rule:

- **Upload file checks.** A file rejected at validation (`audio_unreadable`, `unsupported_audio`, `audio_too_large`, `audio_too_long`, `interview_too_long`, and, from the coded-portion check before transcription, `session_too_long` and `invalid_coded_span`) is discarded, and its unit is refunded unconditionally as part of the discard.
- **Report already delivered.** If a run is already `done` when the session later fails, for example the report was published but its tips failed, the caller passes `refundable=False` and the unit stays used.

[Error code registry](../../../onolys/api/src/onolys_api/utils/error_codes.py) · [Refund rule](../../../onolys/api/src/onolys_api/usage/allowance.py)

## Cancel, delete and failed

- **Cancel** keeps the unit and records `cancel.counted` (whether a charge was held). A cancelled session is terminal. [Cancel](../../../onolys/api/src/onolys_api/sessions/lifecycle.py)
- **Delete** after submit keeps the unit.
- **Failed is terminal.** Only delete leaves it. There is no retry: the user uploads again, which is a new submit that takes a new unit and checks the cap again. A refund is the last step of processing; nothing restarts the session afterwards. [Transitions](../../../onolys/api/src/onolys_api/utils/constants.py) · [Session lifecycle](session-lifecycle.md)

## Practice interviews

An interview follows the same shape with its own counter.

- **Unit at create.** `POST /v1/interviews` takes one `interview` unit from `reservation_month`, in the same transaction that writes the interview.
- **Short-interview refund.** When an interview ends or is abandoned, it is refunded if its best known elapsed time is under `AI_ABANDON_COUNT_SECONDS` (default 30 seconds). A relay that is still connected has its last checkpoint aged by the time since it was seen, so a stale duration cannot dodge the charge. If the cleanup task cannot be queued at create, the interview is abandoned and always refunded. The result is stored in the interview's `refunded` field, and a state change that already happened never refunds twice.
- **One open at a time.** An interview is open while it is `created` or `live`. Create abandons the caller's earlier open interviews first (with the same refund rule). The create transaction then checks `open_interview_exists`; if one is still open, for example from a race, the request answers `409 conflict` and nothing is charged.

[Interview service](../../../onolys/api/src/onolys_api/voice/service.py) · [Open-interview check](../../../onolys/api/src/onolys_api/usage/slots.py)

## Guarantees

- **Same transaction as the state change.** A charge commits with the submit's state change, and a refund commits with the write of `failed` (or the discard, or the interview's end). Either both happen or neither does.
- **Refund once.** `charge.state` goes `held` to `refunded` once. The failure writers (worker failure in validate or transcribe, run failure, stale-session sweep) race each other, and only the first commit refunds. An interview's state change is its refund key.
- **Refunds are logged after commit.** The caller emits one structured event `usage_refund` for a refund in the committing transaction with `uid_hash`, `kind` (`session` or `interview`), `error_code` (the failure that refunded a session) or `reason` (the discard code, or the interview's end state), `reservation_month`, and `session_id` or `interview_id`. Find refund patterns in Cloud Logging with `jsonPayload.message="usage_refund"`, then group by `jsonPayload.error_code` or `jsonPayload.uid_hash`. There is no refund cap.
- **Charges and cap rejections are logged.** The caller emits `usage_charge` with `outcome=success` after a new charge commits, or `outcome=error` and the cap error code if a charge is refused at the monthly cap.
- **Counted is recorded.** The stored error and the status document carry `counted`, whether the unit stayed used.
- **Cap checked only at charge.** A refund never checks a cap, and a stored refund goes to the month the unit was taken from, even after a month change.

## Call sites

The usage endpoint reads through `Usage.view(...)`. Writes go through `Usage.session(...)` or `Usage.interview(...)`, both of which construct the object without reading Firestore.

| Site | Call | Why |
| --- | --- | --- |
| `transition_session`, submit | `.charge(n_runs, defaults=)` | Cap gate before any paid transcription or model call |
| `transition_session`, failed write | `.refund(err)`, then `.counted` | Validate or transcribe failure |
| `fail_run_attempt` (`pipeline/run.py`) | `.refund(err, run_status=)` | Run failure |
| `fail_stale_session` (`sessions/sweep.py`) | `.refund(err, run_status=)` | Session stuck past its deadline |
| `discard_failed_upload` (`sessions/deletion.py`) | `.refund()` | A rejected file costs nothing |
| `cancel_session` | `charge_counted(charge)` | Cancel keeps the unit and records `counted` |
| `create_interview_reserved` | `open_interview_exists`, then `.charge(defaults=)` | One open interview; unit at create |
| `transition_interview` | `.refund_interview(now, settings, reason=)` | Settle a short interview or reverse a failed start |

Callers read the reserved run and other transaction inputs before invoking a charge or refund. Usage methods read the allowance counters before writing, and callers write the new state afterward. [Call sites](../../../onolys/api/src/onolys_api/usage/allowance.py)

## Where to change what

| To change | Edit |
| --- | --- |
| Default monthly caps | `SESSION_CAP_MONTH`, `AI_CAP_MONTH` in [`Settings`](../../../onolys/api/src/onolys_api/utils/config.py) |
| One user's cap | `users/{uid}.limits.<eval or interview>.month` in Firestore |
| Which failures refund | The `refund` flag of the code's `ErrorCode` member in [`utils/error_codes.py`](../../../onolys/api/src/onolys_api/utils/error_codes.py), and the [error codes](../reference/error-codes.md) table; the rule itself is `refund_applies` in [`usage/allowance.py`](../../../onolys/api/src/onolys_api/usage/allowance.py) |
| Short-interview threshold | `AI_ABANDON_COUNT_SECONDS` in [`Settings`](../../../onolys/api/src/onolys_api/utils/config.py) |
| `GET /v1/usage` snapshot | [`Usage.view`](../../../onolys/api/src/onolys_api/usage/allowance.py) |
| Cap and month arithmetic | [`usage/limits.py`](../../../onolys/api/src/onolys_api/usage/limits.py) |
| One-open-interview rule | [`usage/slots.py`](../../../onolys/api/src/onolys_api/usage/slots.py) |
| Stored usage and user documents | [`usage/docs.py`](../../../onolys/api/src/onolys_api/usage/docs.py) and the [data model](../reference/data-model.md) |
