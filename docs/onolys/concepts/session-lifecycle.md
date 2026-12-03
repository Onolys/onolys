# Session lifecycle

Audience: contributors and coding agents.

A recording session typically moves from `created` through upload, validation and transcription to `awaiting_input`. A prepared transcript can take the session directly from `created` to `awaiting_input`. Starting the first coding run moves the session to `running`. A successful run ends in `report_ready`.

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

    created --> uploading
    uploading --> validating
    validating --> transcribing
    transcribing --> awaiting_input
    awaiting_input --> running
    running --> report_ready

    created --> awaiting_input
    created --> upload_incomplete
    uploading --> uploading
    uploading --> upload_incomplete
    upload_incomplete --> uploading
    upload_incomplete --> validating

    validating --> failed
    transcribing --> failed
    running --> failed
    failed --> validating
    failed --> transcribing
    failed --> running
    report_ready --> running

    created --> cancelled
    uploading --> cancelled
    upload_incomplete --> cancelled
    validating --> cancelled
    transcribing --> cancelled
    awaiting_input --> cancelled
    running --> cancelled
```
Source: [`STATES` and `TRANSITIONS`](../../../onolys/api/src/onolys_api/utils/constants.py).

Every state shown can move to `deleting`. That state is terminal and has no outgoing transitions. `upload_failed` belongs only to the status document, which briefly keeps the error after a rejected upload is discarded. [Upload cleanup](../../../onolys/api/src/onolys_api/sessions/deletion.py).

The transition table includes `report_ready` → `running`. After a report is published, the public `POST /v1/sessions/{id}/runs` endpoint rejects a start with `409 rating_final`. [Run endpoint](../../../onolys/api/src/onolys_api/routes/runs.py) · [Report check](../../../onolys/api/src/onolys_api/sessions/state.py)

A fresh signed URL can resume an incomplete upload. Retrying a failed session resumes the step that failed, subject to the retry rules. Cancelling stops processing without deleting session data. Staged objects under `uploads/` are subject to the storage bucket's one-day expiration rule. [Retry logic](../../../onolys/api/src/onolys_api/pipeline/start.py) · [Cancellation](../../../onolys/api/src/onolys_api/sessions/lifecycle.py) · [Storage lifecycle](../../../onolys/infra/modules/runtime-core/main.tf)
