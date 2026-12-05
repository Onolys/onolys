# Session lifecycle

Audience: contributors and coding agents.

A recording session typically moves from `created` through upload, validation and transcription to `awaiting_input`. The transcribe step detects the clinician and saves it with the transcript in the same write that sets `awaiting_input`. A prepared transcript can take the session directly from `created` to `awaiting_input`; unless it already assigns roles, it gets the same detection before it is charged or stored. The first coding run starts automatically once the inputs are ready and moves the session to `running`. A successful run ends in `report_ready`.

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

    created -->|"user cancels"| cancelled
    uploading --> cancelled
    upload_incomplete --> cancelled
    validating --> cancelled
    transcribing --> cancelled
    awaiting_input --> cancelled
    running --> cancelled
```
Source: [`STATES` and `TRANSITIONS`](../../../onolys/api/src/onolys_api/utils/constants.py), [upload](../../../onolys/api/src/onolys_api/audio/uploads.py), [validation](../../../onolys/api/src/onolys_api/audio/validate.py), [transcription](../../../onolys/api/src/onolys_api/transcription/transcribe.py), [run](../../../onolys/api/src/onolys_api/pipeline/run.py) and [stale-upload sweep](../../../onolys/api/src/onolys_api/sessions/sweep.py).

Every state shown can move to `deleting`. That state is terminal and has no outgoing transitions. `upload_failed` belongs only to the status document, which briefly keeps the error after a rejected upload is discarded. [Upload cleanup](../../../onolys/api/src/onolys_api/sessions/deletion.py).

`report_ready`, `failed` and `cancelled` are terminal: only delete leaves them. A failed session is never retried or restarted; the user uploads again to start a new session. [Transitions](../../../onolys/api/src/onolys_api/utils/constants.py)

A fresh signed URL can resume an incomplete upload. Cancelling stops processing without deleting session data. Staged objects under `uploads/` are subject to the storage bucket's one-day expiration rule. [Cancellation](../../../onolys/api/src/onolys_api/sessions/lifecycle.py) · [Storage lifecycle](../../../onolys/infra/modules/runtime-core/main.tf)

## Monthly charge

A session takes one monthly unit when its input is submitted and gives it back only for a failure that is not the user's fault. [Usage](usage.md) explains the rule, the caps and every call site.

## Sweep

A Cloud Scheduler job named `sweep-<env>` sends `POST /tasks/sweep` to the worker every 15 minutes. The sweep moves a `created` or `uploading` session past its upload window to `upload_incomplete`, fails sessions stuck in any other processing step past their deadline, and finishes deletes that were interrupted. It means a stuck session settles even if nobody opens the page. Each tick is one short request, and its queries are limited to a batch of 25 at a time. [Sweep code](../../../onolys/api/src/onolys_api/sessions/sweep.py) · [Scheduler job](../../../onolys/infra/modules/runtime-core/main.tf) · [Worker route](../../../onolys/api/src/onolys_api/routes/tasks.py)
