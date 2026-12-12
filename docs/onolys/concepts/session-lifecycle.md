# Session lifecycle

Audience: contributors and coding agents.

Completing a recording upload requires a final change goal. The worker validates the audio and saves the transcript. If the standalone clinician detection pipeline calls for detection, the session enters `detecting` and the worker queues a separate task. The worker reserves the first scoring run and records the clinician in one transaction. With a complete role assignment, transcription reserves the run directly. A successful run ends in `report_ready`.

```mermaid
flowchart TD
    created["created"]
    uploading["uploading"]
    upload_incomplete["upload_incomplete"]
    validating["validating"]
    transcribing["transcribing"]
    detecting["detecting"]
    running["running"]
    report_ready["report_ready"]
    failed["failed"]
    cancelled["cancelled"]

    created -->|"upload URL issued"| uploading
    uploading -->|"upload complete"| validating
    validating -->|"audio checked and converted"| transcribing
    transcribing -->|"pipeline calls for detection"| detecting
    transcribing -->|"assigned roles, run reserved"| running
    detecting -->|"clinician assigned and run reserved"| running
    running -->|"report published"| report_ready

    created -->|"no upload before deadline"| upload_incomplete
    uploading -->|"new upload URL"| uploading
    uploading -->|"no upload before deadline"| upload_incomplete
    upload_incomplete -->|"fresh URL"| uploading
    upload_incomplete -->|"late upload completes"| validating

    validating -->|"step failed"| failed
    transcribing -->|"step failed"| failed
    detecting -->|"step failed"| failed
    running -->|"step failed"| failed

    created -->|"user cancels"| cancelled
    uploading --> cancelled
    upload_incomplete --> cancelled
    validating --> cancelled
    transcribing --> cancelled
    detecting --> cancelled
    running --> cancelled
```
Source: [`STATES` and `TRANSITIONS`](../../../onolys/api/src/onolys_api/utils/constants.py), [upload](../../../onolys/api/src/onolys_api/audio/uploads.py), [validation](../../../onolys/api/src/onolys_api/audio/validate.py), [transcription](../../../onolys/api/src/onolys_api/transcription/transcribe.py), [clinician detection](../../../onolys/api/src/onolys_api/pipeline/clinician_detection.py), [run reservation](../../../onolys/api/src/onolys_api/pipeline/reservations.py), [run](../../../onolys/api/src/onolys_api/pipeline/run.py) and [stale-upload sweep](../../../onolys/api/src/onolys_api/sessions/sweep.py).

Every state shown can move to `deleting`. That state is terminal and has no outgoing transitions. `upload_failed` belongs only to the status document, which briefly keeps the error after a rejected upload is discarded. [Upload cleanup](../../../onolys/api/src/onolys_api/sessions/deletion.py).

`report_ready`, `failed` and `cancelled` are terminal: only delete leaves them. A failed session is never retried or restarted; the user uploads again to start a new session. [Transitions](../../../onolys/api/src/onolys_api/utils/constants.py)

A fresh signed URL can resume an incomplete upload. Cancelling stops processing without deleting session data. Staged objects under `uploads/` are subject to the storage bucket's one-day expiration rule. [Cancellation](../../../onolys/api/src/onolys_api/sessions/lifecycle.py) · [Storage lifecycle](../../../onolys/infra/modules/runtime-core/main.tf)

## Monthly charge

Completing a regular recording upload charges its configured number of coding units. A subsequent failure is refunded according to its error code. [Usage](usage.md) explains the rule, the caps and every call site.

## Sweep

A Cloud Scheduler job named `sweep-<env>` sends `POST /tasks/sweep` to the worker every 15 minutes. The sweep moves a `created` or `uploading` session past its upload window to `upload_incomplete`, fails sessions stuck in any other processing step past their deadline, and finishes deletes that were interrupted. It means a stuck session settles even if nobody opens the page. Each tick is one short request, and its queries are limited to a batch of 25 at a time. [Sweep code](../../../onolys/api/src/onolys_api/sessions/sweep.py) · [Scheduler job](../../../onolys/infra/modules/runtime-core/main.tf) · [Worker route](../../../onolys/api/src/onolys_api/routes/tasks.py)
