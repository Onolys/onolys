# Evaluation backend API

Audience: eval users and maintainers.

An allowlisted browser calls `GET /v1/me` with a Firebase ID token. Use the same credential to list datasets, start a run or read Compare. The live site's browser uses the Cloud Run URL in `VITE_EVAL_API_URL`. Frontend previews send the same requests through their Firebase Hosting origin. The worker receives its own authenticated task calls. [Eval infrastructure](../implementation/eval-infrastructure.md)

## Authentication and access

`/healthz` and `/v1/*` require `Authorization: Bearer <Firebase ID token>` issued by `AUTH_PROJECT`. The email must be verified and on the allowlist. Exact origins in `CORS_ORIGINS` can preflight before authentication. Worker routes require a Google OIDC token for `TASKS_SA` and `TASKS_OIDC_AUDIENCE`, as well as Cloud Run invocation permission in the deployed environment.

| Response | Meaning |
|---|---|
| `401 unauthenticated` | Missing or invalid credentials. The response includes `WWW-Authenticate: Bearer`. |
| `403 email_unverified` | Missing or unverified Firebase email. |
| `403 no_access` | Verified account outside the eval allowlist. |
| `503 upstream_unavailable` | The signing certificates cannot be obtained. |
| `404` | The record is missing or inaccessible to this caller. |

## Upload and run access

The Firebase user owns each upload and run. Only the upload owner can read or mutate the upload record. All allowlisted users can read saved runs, inspect their outputs and use them in Compare, including upload-backed runs and reruns. Only the run owner can rerun, cancel or delete it. Authenticated API responses use `Cache-Control: private, no-store`.

## Routes

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/healthz` | Read authenticated service status. |
| `GET` | `/v1/me` | Confirm access. |
| `GET` | `/v1/options` | List tasks and their labels, evaluations, model kinds, tiers, efforts and the production default selection. |
| `GET` | `/v1/datasets` | List dataset metadata, supported tasks and per-dataset manifest errors. |
| `GET` | `/v1/datasets/{dataset_id}` | Read ordered sessions, supported tasks, available gold and coded spans.
| `GET` | `/v1/datasets/{dataset_id}/preview` | Read one transcript excerpt with available human behavior codes and a 15-minute signed recording URL when published. |
| `POST` | `/v1/uploads` | Upload a transcript and optional gold as multipart form data. |
| `POST` | `/v1/uploads/audio` | Request a signed storage target for a recording. |
| `POST` | `/v1/uploads/{upload_id}/complete` | Verify uploaded bytes and start transcription. |
| `GET` | `/v1/uploads/{upload_id}` | Read upload status and available speaker samples. |
| `POST` | `/v1/uploads/{upload_id}/speakers` | Confirm the clinician speaker. |
| `POST` | `/v1/runs` | Launch one run per compatible model combo for detection, or per evaluation and combo for coding. |
| `GET` | `/v1/runs` | Return the complete saved-run directory newest first in `{"runs": [...]}`. |
| `GET` | `/v1/runs/{run_id}` | Read progress, units, saved configuration and usage. |
| `GET` | `/v1/runs/{run_id}/units/{unit_id}/output` | Read saved output for a completed unit. |
| `POST` | `/v1/runs/{run_id}/cancel` | Cancel work that has yet to start. |
| `POST` | `/v1/runs/{run_id}/rerun` | Queue the saved inputs and route with the installed engine. |
| `POST` | `/v1/runs/{run_id}/delete` | Queue deletion of an owned finished run or retry a failed deletion. |
| `GET` | `/v1/compare/reports` | List report tabs. Coding comparisons also return MITI codes. |
| `GET` | `/v1/compare/reports/{tab_id}` | Read a tab's metrics, coverage and session labels. |
| `GET` | `/v1/compare/reasoning` | Page through saved rationales and eligible human notes. |
| `GET` | `/v1/compare/line-matches` | Read aligned human-line counts. |
| `GET` | `/v1/compare/line-table` | Read line agreement per run and session. |
| `GET` | `/v1/compare/lines` | Read line evidence for one or all sessions. |
| `GET` | `/v1/compare/globals` | Read saved global ratings and evidence. |
| `GET` | `/v1/compare/turn` | Read saved human and engine output for a turn. |
| `GET` | `/v1/engine/changelog` | Read engine release notes, with exclusive `after` and inclusive `upto` bounds. |
| `POST` | `/tasks/cell` | Execute an admitted cell. |
| `POST` | `/tasks/prepare` | Pin launch inputs and make its saved runs ready to schedule. |
| `POST` | `/tasks/tick` | Update a run and admit eligible cells. |
| `POST` | `/tasks/sweep` | Reconcile stale work in bounded batches. |
| `POST` | `/tasks/delete` | Delete run artifacts and records. |
| `POST` | `/tasks/transcribe` | Transcribe a saved recording for speaker confirmation. |

Run summaries expose `can_manage` for ownership, a display label in `created_by`, an opaque `creator_key` for grouping users and `protocol_version` when saved. Creator fields can be null on a run without a saved creator. For Compare, `runs` takes up to four comma-separated IDs. An inaccessible run yields `404 not_found`. The runs must share a task, the same dataset or upload, and at least one matching pinned session across the selection. Compare computes results over the shared sessions. For detection, `GET /v1/compare/reports` lists the available tabs after checking access and matching pinned inputs, even while prepared runs are active. Compare returns `409 invalid_state` before input preparation finishes or when reading a tab while a selected run is active. Each finished coding run needs at least one completed unit. Each finished detection run needs at least one completed or failed unit. A changed transcript (`conflict`) or missing one (`not_found`) in the all-lines response leaves that session in `unavailable` with that code.

## Errors

Every HTTP failure body is `{"error": {"code", "message"}}`. The `code` is a member of the shared `ErrorCode` registry in [`error-codes.md`](../../onolys/reference/error-codes.md) and the `message` is that code's registry text, never an instance value. There is no `field`. Eval raises only through `error(ErrorCode.X, detail=..., exc=...)` in [`errors.py`](../../../eval/backend/src/onolys_eval_backend/errors.py): the status and message come from the registry, and `detail` (a message with the real ids, sizes, limits and states; never transcript text, filenames, emails or raw uids) and `exc` are logged together in one `api_error` event and never sent. A request that fails validation logs one `request_invalid` event (request sources and error types only). Framework errors (invalid request shape, unknown route) use the same body with `invalid_parameters`, `not_found` or `method_not_allowed`.

Runs, units and uploads store the registry identifier as `error_code`. Run and unit responses expose that field as a string or null. A failed upload status returns `error` with the registry code and message.

| Case | Code |
|---|---|
| Unknown, foreign or unreadable run, upload, dataset, unit or report tab | `not_found` (404) |
| Invalid cursor, filter, run selection (incl. a selection over the compare read limit), upload field, body or task payload | `invalid_parameters` (422) |
| Run still active when deleting, upload not ready, nothing to compare yet | `invalid_state` (409) |
| Duplicate launch, changed saved inputs (transcript or gold), a lost speaker-choice race | `conflict` (409) |
| Declared recording size exceeds the signed-target limit | `body_too_large` (413) |
| Storage or catalog unavailable | `upstream_unavailable` (503) |
| A submitted request reached its start deadline or transcription exceeded its budget | `deadline_exceeded` (504 for an HTTP request) |

## Upload and launch details

- The signed recording upload accepts up to 300 MiB. Upload to the returned URL with its required headers, then call `complete`. Optional audio gold goes in the signed-target request. The signed URL expires after 15 minutes. The browser allows a separate 12-minute transfer budget for the direct storage PUT.
- A multipart request allows up to 1 MiB each for transcript and gold, plus up to 64 KiB for framing and fields. The JSON body limit is 1 MiB plus 64 KiB. Exceeding a limit yields `413`. Use a signed target for recordings.
- When transcript language is omitted, eval uses the transcript language when available and `auto` otherwise. Conflicting roles for the same speaker return `422 invalid_parameters`. Speaker confirmation can fill in missing roles.
- A launch returns `200` with `launch_id` and its queued `runs` after saving the run records. The worker imports and validates the inputs before scheduling model calls. Input preparation errors appear on the same records as `failed` with an `error_code`. An upload must already be ready when the launch is submitted.
- Preparation checks the pinned inputs against matching active or done runs. If it finds a duplicate, it saves `conflict` on the requested runs and queues no model calls. An identical request submitted shortly afterward returns `409 conflict` with the current matches in `matches`. A request with `allow_duplicates` can repeat the work intentionally. The execution grid accepts one or three repeats and up to 499 units.
- For a labeled run, the gold and selected transcript span must match.

## Submission deadline and deletion

The web client gives authenticated API requests a 30-second budget, including token lookup, any authenticated replay and response download. On `POST` it sends `X-Eval-Start-By` as a Unix timestamp in milliseconds. The API checks that optional deadline after authentication and request-body buffering, before dispatching to the route. An expired deadline returns `504 deadline_exceeded`. An in-flight operation can continue after the browser gives up waiting.

To delete an owned run, send `{"confirm_run_id":"<run_id>"}`. `202` acknowledges that the deletion is queued. Read `GET /v1/runs/{run_id}` until it returns `404` to confirm removal. The run stays in `deleting` while the worker retries. Its detail response includes the saved summary with an empty `units` list and zero live counts. If the retries are exhausted, the run remains visible with `delete_error`, and the owner can submit deletion again. [Deletion route and worker](../../../eval/backend/src/onolys_eval_backend/eval_delete.py)

## Run task

`POST /v1/runs` requires `task` to be `coding` or `clinician_detection`. Coding requires `engines`. Detection requires `engines` to be empty. The backend stores `clinician-detect` as the reserved engine value for detection. A detection launch creates one run per model combo, with a unit for each session and repeat, within the same 499-unit limit. It runs the [clinician detection pipeline](../../../onolys/engine/src/onolys_engine/config/pipelines/clinician_detection/pipeline.yaml) with the selected chat or classifier model. `GET /v1/options` lists detection when its pipeline includes the detector step. Run summaries derive `task` from the stored engine. Detection runs record the engine version and a null `protocol_version`.

Import requires one confirmed clinician speaker, at least one client turn and a role on each turn. Assigning the same speaker label to both roles is an input error. A transcript with distinct labels can still have a client labeled `unknown`. The detector skips unknown speaker turns, so a session with fewer than two known speakers fails with `speakers_not_separated` and contributes no accuracy. [Session import](../../../eval/backend/src/onolys_eval_backend/eval_sessions.py), [speaker validation](../../../onolys/api/src/onolys_api/utils/transcript_input.py)

The detector gives the model up to ten opening turns from the two known speakers with the most words and labels them A and B in order of first appearance. Chat models answer with structured JSON. A classifier such as Jev uses native Decisions to choose `clinician` or `client` for speaker A. The detector maps the answer back to the original speaker label. The cell worker compares that label with the confirmed clinician's speaker label, then saves the verdict and role labels. [Detector](../../../onolys/engine/src/onolys_engine/implementation/steps/prepare/clinician_detection.py), [cell worker](../../../eval/backend/src/onolys_eval_backend/cell_worker.py)

The unit output endpoint returns the saved report. Chat and classifier reports use the same role labels.

| Field | Meaning |
|---|---|
| `schema` | `detection.v1`. |
| `expected` | `clinician`. |
| `predicted` | The role of the speaker the model selected as clinician. `clinician` for a correct selection and `client` for an incorrect one. |
| `correct` | Whether the model picked the confirmed clinician. |
| `first_speaker_is` | The model's verdict for the first speaker, either `clinician` or `client`. |
| `probabilities` | Answer probabilities for `clinician` and `client` when the model uses native Decisions. |
| `model` | The model that answered. |

The detection tab reports accuracy, per-session verdict coverage, failure counts and estimated costs. Selecting detection and coding runs together returns `422 invalid_parameters`. The line, globals, reasoning and turn endpoints require coding runs.

## Evaluation and model kinds

Model and evaluation kinds must agree. Jev uses `typesafe/jev-1.14.0/none` and returns saved classifier labels and probabilities for parts and globals. The other evaluations use chat models. Launch and rerun reject an incompatible kind with `422 invalid_parameters`.

## Service settings

| Setting | Purpose |
|---|---|
| `ENV`, `GCP_PROJECT`, `REGION` | Service mode, cloud project and region. `local` and `test` select local storage and queues. `local` also prefixes run names with `[local]`, cut to the 200-character name limit; see [Run the app and eval on local code](../../local-run.md). |
| `AUTH_PROJECT`, `ALLOWED_EMAILS`, `UID_HMAC_KEY` | Token issuer, verified-email allowlist and key for deriving user identifiers. |
| `DATASETS_BUCKET`, `SESSION_BUCKET` | Reference inputs and upload/output artifacts. Cloud Run requires both. |
| `TASKS_QUEUE`, `TASKS_SA`, `WORKER_URL`, `TASKS_OIDC_AUDIENCE` | Queue, task identity, worker address and expected token audience. |
| `DEFAULT_PRESET`, `ROUTES_FILE` | Preset and route file used by eval execution. |
| `PROD_ROUTES_FILE` | Catalog label only. The image defaults to `/app/config/prod/routes.yaml`. |
| `MAX_PER_PROVIDER` | Required positive limit on simultaneous cells per provider. |
| `CORS_ORIGINS` | Exact origins allowed to preflight. Defaults to empty. |
| `PRICES_FILE`, `GIT_SHA` | Image price-book path and source commit used in run identity. |
| `FAKE_BLOB_DIR`, `FAKE_BLOB_BASE_URL`, `BLOB_SIGNER_EMAIL` | Optional local blob settings and signing service account. |

See [validated service settings](../../../eval/backend/src/onolys_eval_backend/config.py).

## Browser contract

See the [generated browser types](../../../eval/web/src/generated/schema.d.ts). The [offline schema generator](../../../eval/backend/tools/gen_contract.py) builds OpenAPI without an app deployment. [CI and development commands](../implementation/eval-infrastructure.md#ci-and-local-checks).
