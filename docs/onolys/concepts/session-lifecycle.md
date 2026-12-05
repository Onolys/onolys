# Session lifecycle

Audience: contributors and coding agents.

A recording session typically moves from `created` through upload, validation and transcription to `awaiting_input`. The transcribe step detects the clinician and saves it with the transcript in the same write that sets `awaiting_input`. A prepared transcript can take the session directly from `created` to `awaiting_input`; unless it already assigns roles, it gets the same detection before it is charged or stored. Starting the first coding run moves the session to `running`. If the run slot is busy, or an older session of the same user is already waiting, the session moves to `queued` (shown as "Waiting") instead, with no error and no charge. A successful run ends in `report_ready`.

```mermaid
flowchart TD
    created["created"]
    uploading["uploading"]
    upload_incomplete["upload_incomplete"]
    validating["validating"]
    transcribing["transcribing"]
    awaiting_input["awaiting_input"]
    running["running"]
    report_ready["report_ready"]
    failed["failed"]
    cancelled["cancelled"]

    created -->|"upload URL issued"| uploading
    uploading -->|"upload complete"| validating
    validating -->|"audio checked and converted"| transcribing
    transcribing -->|"transcript saved"| awaiting_input
    awaiting_input -->|"coding run starts"| running
    awaiting_input -->|"no free run slot"| queued
    queued -->|"slot frees, oldest first"| running
    running -->|"report published"| report_ready

    created -->|"transcript supplied"| awaiting_input
    created -->|"no upload before deadline"| upload_incomplete
    uploading -->|"new upload URL"| uploading
    uploading -->|"no upload before deadline"| upload_incomplete
    upload_incomplete -->|"fresh URL"| uploading
    upload_incomplete -->|"late upload completes"| validating

    validating -->|"step failed"| failed
    transcribing -->|"step failed"| failed
    running -->|"step failed"| failed
    failed -->|"retry resumes the failed step"| validating
    failed --> transcribing
    failed --> running
    failed -->|"retry, slot busy"| queued
    report_ready --> running

    created -->|"user cancels"| cancelled
    uploading --> cancelled
    upload_incomplete --> cancelled
    validating --> cancelled
    transcribing --> cancelled
    awaiting_input --> cancelled
    queued --> cancelled
    running --> cancelled
```
Source: [`STATES` and `TRANSITIONS`](../../../onolys/api/src/onolys_api/utils/constants.py), [upload](../../../onolys/api/src/onolys_api/audio/uploads.py), [validation](../../../onolys/api/src/onolys_api/audio/validate.py), [transcription](../../../onolys/api/src/onolys_api/transcription/transcribe.py), [run](../../../onolys/api/src/onolys_api/pipeline/run.py) and [stale-upload sweep](../../../onolys/api/src/onolys_api/sessions/sweep.py).

Every state shown can move to `deleting`. That state is terminal and has no outgoing transitions. `upload_failed` belongs only to the status document, which briefly keeps the error after a rejected upload is discarded. [Upload cleanup](../../../onolys/api/src/onolys_api/sessions/deletion.py).

The transition table includes `report_ready` → `running`, but no public endpoint starts a run: there is no manual start route. A run starts from the rating submit, from retry, or from the queue. [Run routes](../../../onolys/api/src/onolys_api/routes/runs.py) · [Report check](../../../onolys/api/src/onolys_api/sessions/state.py)

`queued` means the session is ready but waiting for a free run slot (`max_active_runs`, default 1, per user). It is entered from `awaiting_input` or `failed` (a retry while the slot is busy), is never marked stale, can be cancelled or deleted, and reports progress 40. Sessions start first in, first out per user by `stage_started_at`. When a slot is released (a report is published, a run fails, the stale-run sweep fails a run, a cancel or delete, or a failed enqueue is undone), the user's oldest queued session starts by itself. Time spent in `awaiting_input` and `queued` both count toward `waited_ms`. A retry that queues is charged again like any retry (`retry_count` + 1) and answers `status: "queued"` with `run_id: null`; the later start neither charges nor counts again. [State table](../../../onolys/api/src/onolys_api/utils/constants.py) · [Start and queue](../../../onolys/api/src/onolys_api/pipeline/start.py)

A fresh signed URL can resume an incomplete upload. Retrying a failed session resumes the step that failed, subject to the retry rules. Cancelling stops processing without deleting session data. Staged objects under `uploads/` are subject to the storage bucket's one-day expiration rule. [Retry logic](../../../onolys/api/src/onolys_api/pipeline/start.py) · [Cancellation](../../../onolys/api/src/onolys_api/sessions/lifecycle.py) · [Storage lifecycle](../../../onolys/infra/modules/runtime-core/main.tf)

## Monthly charge

A session is charged one unit of the user's monthly allowance when its input is submitted (audio upload completed or transcript saved), and the charge is refunded in the same transaction that writes `failed` for a system failure. A file the upload checks reject (`audio_unreadable`, `unsupported_audio`, `audio_too_large`, `audio_too_long`) costs nothing: its unit is refunded as the upload is discarded. `no_speech`, cancel and delete do not refund, and neither does a published report whose tips failed. Retrying a refunded session charges it again, and at the cap the retry answers 429 and the session stays failed. [Charge code](../../../onolys/api/src/onolys_api/usage/charge.py) · [Upload discard](../../../onolys/api/src/onolys_api/audio/uploads.py)

## Sweep

A Cloud Scheduler job named `sweep-<env>` sends `POST /tasks/sweep` to the worker every 15 minutes. The sweep moves a `created` or `uploading` session past its upload window to `upload_incomplete`, fails sessions stuck in any other processing step past their deadline, finishes deletes that were interrupted, frees run slots that leaked when a run ended without releasing its slot, and runs a backup pass that starts queued sessions whose start was missed (`SweepResult.started`). It means a stuck session settles even if nobody opens the page. Each tick is one short request, and its queries are limited to a batch of 25 at a time. [Sweep code](../../../onolys/api/src/onolys_api/sessions/sweep.py) · [Scheduler job](../../../onolys/infra/modules/runtime-core/main.tf) · [Worker route](../../../onolys/api/src/onolys_api/routes/tasks.py)
