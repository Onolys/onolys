# Evaluation backend API

Audience: eval users and maintainers

The API base is the Cloud Run URL of `onolys-eval-backend-eval`. The release
workflow passes it to the web build as `VITE_EVAL_API_URL`. Cloud Tasks and Cloud
Scheduler call the private `onolys-worker-eval` service. [Deployment reference](../implementation/isolated-environments.md)

## Browser contract

From the repository root, install the locked eval backend and web dependencies
and generate the browser client contract.

```bash
uv sync --frozen --package onolys-eval-backend
npm --prefix eval/web ci
npm --prefix eval/web run gen:api
```

The generator reads the FastAPI app's OpenAPI schema offline. It writes the
TypeScript endpoint types and shared run states, limits, and error guidance to
[eval web's generated files](../../../eval/web/src/generated/). The browser calls
the API with `openapi-fetch` and validates Compare responses before rendering.
CI checks that changes to the backend or web leave both generated files current.
The [shared matrix cases](../../../eval/fixtures/selection_cases.json) cover the client preview and
backend run-size rules.

## Authentication

Every `/v1/*` request and `/healthz` require
`Authorization: Bearer <Firebase ID token>` from the configured `AUTH_PROJECT`
(`onolys-eval` in the deployed environment). The token must have a verified
email that matches `ALLOWED_EMAILS` after trimming and lowercasing. Browser CORS
preflights are handled before authentication for origins listed in
`CORS_ORIGINS`.

Every `/tasks/*` request requires a Google OIDC bearer token for `TASKS_SA` with
audience `TASKS_OIDC_AUDIENCE`. The private worker also requires Cloud Run
Invoker permission. Cloud Tasks headers are request metadata.

The middleware returns `{"error":{"code":"…","message":"…"}}`. HTTP 401
responses include `WWW-Authenticate: Bearer`.

| Condition | HTTP status | Error code | Message |
|---|---|---|---|
| Missing bearer token or invalid Firebase or task token, including incorrect project, task identity or audience | 401 | `unauthenticated` | Authentication required. |
| Firebase email missing or unverified | 403 | `email_unverified` | Not allowed. |
| Verified Firebase email outside the allowlist | 403 | `not_allowlisted` | Not allowed. |
| Upstream signing certificates unavailable | 503 | `upstream_unavailable` | Service temporarily unavailable. |

## Upload and run access

The verified Firebase user ID owns each upload and each new run. Only the
owner can check, complete, confirm speakers for, or start a run from an
upload. An upload-backed run stays private.

Reference dataset runs are also private by default. Set
`"share_reference": true` in the launch request to let other allowlisted eval
users read the run, its outputs, and comparisons that include it. Only the
owner can cancel, delete, or rerun it. A rerun starts private.

History and duplicate matches include the caller's runs and shared reference
runs. Run summaries include `can_manage` for owner actions. If any selected run
is inaccessible, Compare returns 404 before loading its results. Uploads and
runs without an owner are also unavailable to user requests. The API returns
`Cache-Control: private, no-store` on `/v1/` responses that serve these records,
including authorization errors and unexpected server errors.

## Service settings

| Environment variable | Required or default | Purpose |
|---|---|---|
| `AUTH_PROJECT` | Required | Firebase project for user token verification |
| `ALLOWED_EMAILS` | Required, at least one email | Comma-separated verified emails allowed to use eval |
| `CORS_ORIGINS` | Empty | Comma-separated exact origins allowed to call the API from a browser |
| `ENV` | Required | Runtime mode. `local` and `test` use local blobs and in-process queues |
| `GCP_PROJECT`, `REGION` | Required | Cloud project and region |
| `DATASETS_BUCKET` | Required | Dataset manifests, transcripts and gold |
| `AUDIO_BUCKET` | Required in Cloud Run | Uploaded recordings and eval artifacts |
| `UID_HMAC_KEY` | Required | Key for hashing user identifiers |
| `TASKS_QUEUE`, `TASKS_SA` | Required | Short Cloud Tasks queue name and OIDC invoker identity |
| `WORKER_URL` | Required | Private worker base URL |
| `TASKS_OIDC_AUDIENCE` | Required | Expected task token audience, set to `WORKER_URL` in Cloud Run |
| `DEFAULT_PRESET`, `ROUTES_FILE` | Required | Configured route profile and YAML file used to resolve run routes |
| `PROD_ROUTES_FILE` | `/app/config/prod/routes.yaml` in the eval image | Overrides the prod routes file used to label the default model selection "(prod)". Execution uses `ROUTES_FILE` |
| `PRICES_FILE` | Required (set in the image) | Path to `onolys/infra/prices.yaml`, the price book used to estimate run cost |
| `GIT_SHA` | Git HEAD in a source checkout for run identity | Release commit recorded in run identity and structured logs |
| `MAX_PER_PROVIDER` | Required, set by infra | Maximum in-flight evaluation cells per provider |
| `BLOB_SIGNER_EMAIL` | Empty | Service account used to sign storage uploads |
| `FAKE_BLOB_DIR`, `FAKE_BLOB_BASE_URL` | Empty | Local blob storage directory and base URL for local signed upload targets |

The cell deadline is 840 seconds. The LLM router allows one internal retry and
opens a 30-second cooldown after its five-failure threshold.

## Routes

The comparison routes take a `runs` query parameter with up to four
comma-separated run IDs from the same session set. Compare checks the pinned transcript,
gold, coded span, language, clinician speaker and change goal for each item, including
when a run was saved with an older session-set hash. Engine, model selection and
repeat count can differ.

To upload a recording of up to 300 MiB, start it with `POST /v1/uploads/audio`,
send the recording bytes using the returned signed PUT URL and headers, then
call `POST /v1/uploads/{upload_id}/complete` after the transfer. Optional gold
for a recording goes in the start request as JSON.

JSON request bodies can be up to 1,114,112 bytes (1 MiB plus 64 KiB).
Multipart uploads allow up to 1 MiB each for the transcript and optional gold,
with a total request limit of 2 MiB plus 64 KiB. Exceeding a limit returns 413
`upload_too_large`. Sending a recording to the multipart route returns 415
`unsupported_media_type` when the request is within the body limit.

If a transcript upload omits its language setting, eval uses the transcript language when
available and keeps `auto` otherwise. Conflicting explicit roles for the same speaker return
422. Missing roles on a transcript upload can be resolved through speaker confirmation.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/healthz` | Return service status to an authenticated user |
| `GET` | `/v1/me` | Confirm Firebase and allowlist access |
| `GET` | `/v1/options` | List MITI evaluations (`miti`, `oneshot-single`, `oneshot-split`, `miti-parts`, `miti-jev`), their compatible model kinds, models with their tiers and efforts, and one default selection shared by dataset and upload inputs |
| `GET` | `/v1/datasets` | List datasets and original-source metadata. Returns `datasets` plus `errors: [{dataset_id, reason}]`, one entry per dataset whose manifest fails to load (short reason, no manifest content; the list still returns 200). A bucket listing failure gives 503 |
| `GET` | `/v1/datasets/{dataset_id}` | List sessions, gold availability and coded spans for a dataset. A dataset whose manifest fails to load gives 503 `Dataset catalog unavailable.` |
| `POST` | `/v1/uploads` | Upload a JSON or plain-text transcript with optional gold and session settings as multipart form data |
| `POST` | `/v1/uploads/audio` | Start browser audio upload and return a signed storage target |
| `POST` | `/v1/uploads/{upload_id}/complete` | Verify the stored recording and queue transcription |
| `GET` | `/v1/uploads/{upload_id}` | Read upload status and available speaker samples |
| `POST` | `/v1/uploads/{upload_id}/speakers` | Confirm the clinician speaker and prepare the transcript |
| `POST` | `/v1/runs` | Launch one run per engine and valid model/tier/effort combination. Unknown evaluation IDs give 422 `Invalid run selection`. Returns `launch_id` and `runs`. Matching runs yield 409 `duplicate_runs` unless `allow_duplicates` is set |
| `GET` | `/v1/runs` | List runs owned by the signed-in account and shared reference runs, with cursor pagination |
| `GET` | `/v1/runs/{run_id}` | Read progress, units, configuration, versions and usage for one run. Each unit includes its combo, combo key, zero-based repeat and error object or null |
| `GET` | `/v1/runs/{run_id}/units/{unit_id}/output` | Read the stored output JSON for a completed unit |
| `POST` | `/v1/runs/{run_id}/cancel` | Request cancellation of work that has yet to start |
| `POST` | `/v1/runs/{run_id}/rerun` | Create one run using the saved input, MITI evaluation and route configuration |
| `POST` | `/v1/runs/{run_id}/delete` | Accept asynchronous deletion of a finished run with `confirm_run_id` in the body. Returns 202 |
| `GET` | `/v1/compare/reports` | List YAML-defined report tabs and MITI codes for the selected evaluations, including `miti-parts` and `miti-jev` |
| `GET` | `/v1/compare/reports/{tab_id}` | Render one report tab with metrics, coverage and session display labels. `miti-parts` and `miti-jev` support line and slot agreement when aligned human labels are available |
| `GET` | `/v1/compare/reasoning` | Page through rationale snippets, evidence and eligible human notes |
| `GET` | `/v1/compare/line-matches` | Return aligned line counts by session |
| `GET` | `/v1/compare/line-table` | Return MITI line agreement and aligned counts per session and run |
| `GET` | `/v1/compare/lines` | Return line evidence and agreement lanes for one or all sessions |
| `GET` | `/v1/compare/globals` | Return saved global ratings, reasons and evidence, filterable by session and global |
| `GET` | `/v1/compare/turn` | Return human codes and saved engine output for a specific session and turn |
| `GET` | `/v1/engine/changelog` | Return installed engine release notes after the exclusive `after` version through the inclusive `upto` version |
| `POST` | `/tasks/cell` | Execute an admitted evaluation cell on the worker |
| `POST` | `/tasks/tick` | Reconcile a run and admit eligible cells |
| `POST` | `/tasks/sweep` | Reconcile stale work on a bounded scheduler pass |
| `POST` | `/tasks/delete` | Clean up artifacts and records for a run marked for deletion |
| `POST` | `/tasks/transcribe` | Transcribe a saved recording so the user can confirm speakers |

## Evaluation and model kinds

`GET /v1/options` includes `engines[].model_kind` and `models[].kind`. Both
fields are required strings with the values `chat` or `classifier`.
`miti-jev` requires `classifier`, which matches the `typesafe` model and its
`jev-1.14.0` tier with effort `none`. The other evaluations require `chat`.

Both launch and rerun return HTTP 422 when an evaluation and model have
different kinds. The response's `error` object has code `model_kind_mismatch`,
a `message`, and the incompatible `engine` and `model` IDs. A launch with
any incompatible pair is rejected in full.

Launches save the selected model kind with the resolved route. Reruns check the
saved kind against the current evaluation, so they can reuse that route after
the model is removed from the catalog. A saved run without model-kind metadata
returns HTTP 422 when rerun.

The unit output route returns the saved `miti-jev` report. Its `classifier`
block contains labels and probabilities for each classified part and global.
