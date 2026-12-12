# Error codes

Audience: API clients and contributors.

Every public error code, what it means, and whether a failed session gets its monthly unit back. The registry is the `ErrorCode` enum in [`utils/error_codes.py`](../../../onolys/api/src/onolys_api/utils/error_codes.py). Example: a recording with no speech fails the session with `no_speech`, and the unit stays used; a recording the model provider could not process fails it with `upstream_unavailable`, and the unit comes back.

## The registry

Each `ErrorCode` member holds eight things:

- `code`: the stable lowercase wire value used in HTTP error details, background status records, and logs.
- `http_status`: the status used by `raise ApiError(ErrorCode.X)`. For a code reserved for background work, this is a registry classification. Reading a failed session still returns HTTP 200.
- `category`: `transient` (a retry may help), `permanent_internal` (our fault, or a request no retry can fix) or `user_file` (the input's fault).
- `message`: fixed wording for HTTP errors that carries no instance values. Background records carry the code, which the web app maps to its own message.
- `refund`: whether a session that fails with this code gets its unit back.
- `job_only`: `True` for codes reserved for background work in the product. The generated API reference lists these codes separately from the HTTP catalogue. Both catalogues cover the API as a whole.
- `eval_error`: `True` for a code only the eval site raises (transcript upload and run/cell failures), never the product API. The generated API reference skips these codes.
- `log_only`: `True` for a code that is logged server-side only and never returned to a client (`email_unconfigured`, `email_send_failed`, `auth_links_failed`). The generated API reference skips these codes.

Facts about one failure go in the structured response fields (`issue`, `period`) or in the log. `ApiError` and `TaskError` take an optional internal `detail`: a message built with the real values of this failure (for example `f"recording size {size} exceeds limit {limit}"`), never transcript text, filenames, emails or raw user ids. They also take `exc`, the cause. `detail` and `exc` are logged together in one event, whenever either is present, and are never in the response body. The log handler reduces the exception to its class name, so its text and traceback never reach the logs.

Code uses the members (`ErrorCode.NO_SPEECH`), never bare strings. The wire enum of the [public error schema](../../contracts/public/errors/public-error-response.schema.json), the failure categories, the retryable codes and the failure messages all derive from this one table. The web app never shows the server's text: it maps each code to its own message and handling in [`onolys/web/src/api/errorCodes.ts`](../../../onolys/web/src/api/errorCodes.ts). Firebase sign-in codes (`auth/...`) come from another source and live in [`design-system/auth/errors.ts`](../../../onolys/web/src/design-system/auth/errors.ts).

For a failed session, read `error.code` on session detail or `error_code` on the session list row. An individual run carries its own `error`, including `run_failed` when the session failure cut the run short. A discarded upload leaves an `upload_failed` Firestore status record with `error_code`. [Session reads](../../../onolys/api/src/onolys_api/routes/sessions.py) · [Run reads](../../../onolys/api/src/onolys_api/routes/runs.py) · [Discard path](../../../onolys/api/src/onolys_api/sessions/deletion.py)

## Refund rule

A session takes its monthly unit when its input is submitted. When it later fails, the failure's code decides ([usage](../concepts/usage.md) has the full flow):

- A code in the registry refunds when its `refund` is `Yes`. Only `no_speech` is `No`.
- A code that is not in the registry (unknown or missing) keeps the unit.
- A file rejected by the upload checks is discarded and its unit is refunded unconditionally, whatever the code.
- A session whose report was already delivered keeps its unit even if it later fails.

Refund only matters for a code a session can fail with. Request errors (a `4xx` answer to a single call) take no unit, so their Refund cell reads `n.a.`. Their registry `refund` flag is not read.

[Refund rule](../../../onolys/api/src/onolys_api/usage/allowance.py)

## Codes

| Error code | HTTP status | Category | Message | Refund | When it happens |
| --- | --- | --- | --- | --- | --- |
| `unsupported_media_type` | 415 | `user_file` | Unsupported media type. | n.a. | An unsupported request content type (`415`), including eval transcript uploads. |
| `empty_transcript` | 422 | `user_file` | The transcript is empty or too short. | n.a. | The eval site's transcript upload with no text or fewer than 50 words (`422`). |
| `invalid_coded_span` | 422 | `user_file` | Choose a valid coded_span within the transcript; time spans require timestamps. | Yes | A `coded_span` that cannot be applied: malformed on a request (`422`), a time span that starts at or after the audio end (upload discarded after audio validation), or a span the transcript does not support. |
| `session_too_long` | 422 | `user_file` | The coded portion exceeds 25 minutes; supply a narrower coded_span. | Yes | The coded portion is over `MITI_MAX_CODED_MINUTES` (25). Refused at session create (`422`) when the span is over the limit, at audio validation when the recording or span is over it (upload discarded), and when a transcript is saved after transcription. |
| `transcript_invalid` | 422 | `user_file` | The transcript could not be read. | n.a. | The eval site's transcript upload that is not valid JSON or UTF-8 text, or breaks the format (`422`). |
| `transcript_too_large` | 413 | `user_file` | The transcript is too large. | n.a. | The eval site's transcript upload over the size, turn, character or speaker limit (`413`). |
| `invalid_parameters` | 422 | `user_file` | The request could not be run with this input. | Yes | A request field is missing or malformed (`422`). Also fails a session when the run's input check rejects its input. |
| `output_invalid` | 500 | `permanent_internal` | The engine returned an answer that did not match its schema. | Yes | The run finished without a valid report. |
| `body_too_large` | 413 | `user_file` | Request body too large. | n.a. | Request body over the size limit (`413`), or a live-interview relay frame over the frame limit. |
| `rate_limited` | 429 | `transient` | Too many requests. Try again shortly. | Yes | A rate limit from the API (`429`), the model provider or the live-interview relay. |
| `not_found` | 404 | `permanent_internal` | Resource not found. | n.a. | No such resource for this user (`404`; never `403`, so ids cannot be probed). The live-interview relay sends it for an interview that is missing or not the caller's. |
| `method_not_allowed` | 405 | `permanent_internal` | Method not allowed. | n.a. | Wrong HTTP method for the path (`405`). |
| `cors_rejected` | 400 | `permanent_internal` | CORS preflight rejected. | n.a. | Browser preflight from an origin that is not allowed. |
| `request_rejected` | 400 | `permanent_internal` | Request could not be served. | n.a. | Any other `4xx` the API does not map to a named code. |
| `upstream_unavailable` | 503 | `transient` | A service we depend on is unavailable. Try again shortly. | Yes | A dependency (storage, database, speech-to-text, model provider, task queue) failed; the step retries, then the session fails. Also a `503`. |
| `deadline_exceeded` | 504 | `transient` | This took too long. Try again, or start a new session. | Yes | A step passed its time budget, or the stale-session sweep found a session stuck past its deadline. |
| `internal_error` | 500 | `permanent_internal` | Something went wrong on our side. Try again, or start a new session. | Yes | An unexpected error, or a configuration fault such as a speech-to-text setup error. Also a `500`. |
| `run_failed` | 500 | `permanent_internal` | The run failed. Start a new session. | n.a. | Stored on a run record that was cut short when its session failed. The session carries the specific code. |
| `unauthenticated` | 401 | `permanent_internal` | Authentication required. | n.a. | Missing, invalid or expired bearer token (`401`). |
| `forbidden` | 403 | `permanent_internal` | Not allowed. | n.a. | A `403` with no more specific code. |
| `invalid_state` | 409 | `permanent_internal` | The session is not in a state that allows this. | n.a. | The call does not fit the session's state, for example audio completion without an upload (`409`). The live-interview relay sends it when the interview is no longer live. |
| `change_goal_required` | 409 | `permanent_internal` | Save a final change goal before completing the upload. | n.a. | Audio completion requires a final rating with a change goal. Validation is queued and usage is charged only after that goal is saved. |
| `rating_final` | 409 | `permanent_internal` | The rating cannot be changed after submission. | n.a. | Attempt to submit a final rating after submission or once a report exists (`409`). |
| `unsupported_audio` | 422 | `user_file` | The audio type is not supported. | Yes | The type is not supported when an upload is requested (`422`), or the file is not a supported audio format or has a video stream (upload discarded). |
| `audio_too_long` | 422 | `user_file` | The recording is too long. | Yes | Recording longer than the speech-to-text provider's limit (upload discarded). |
| `audio_too_large` | 422 | `user_file` | The audio file is larger than 300 MB. | Yes | The declared size at upload request (`422`) or the stored object is over the upload size limit (upload discarded). |
| `audio_unreadable` | 422 | `user_file` | The audio file could not be read. | Yes | No uploaded file, no audio stream, under 1 second, or decoding failed (upload discarded). |
| `no_speech` | 422 | `user_file` | No usable speech was found in the recording. | No | Transcription returned no turns or fewer than 50 words. The unit stays used. |
| `speakers_not_separated` | 422 | `user_file` | The speakers could not be told apart. | Yes | Fewer than two speakers, or the second speaker has under 10% of the words. |
| `transcription_failed` | 500 | `permanent_internal` | The recording could not be transcribed. Upload a different file. | Yes | The speech-to-text provider failed or rejected the recording for good. |
| `rating_invalid` | 422 | `user_file` | The rating card is not valid. | n.a. | The change goal and rating card break shape or length limits (`422`). |
| `monthly_cap_reached` | 429 | `permanent_internal` | Monthly run limit reached. | n.a. | Submit over the monthly coding allowance (`429`). Nothing is written or charged. |
| `interview_cap_reached` | 429 | `permanent_internal` | AI interview limit reached for this month. | n.a. | Interview create over the monthly interview allowance (`429`). |
| `email_unverified` | 403 | `permanent_internal` | Verify your email address to continue. | n.a. | The account's email is not verified (`403`). |
| `conflict` | 409 | `permanent_internal` | Conflict. | n.a. | The request clashes with existing data: an idempotency key reused with a different body, an interview that already has a session, or another interview starting (`409`). |
| `interview_too_long` | 422 | `user_file` | The interview recording is too long. | Yes | A practice-interview recording over the interview limit (upload discarded). |
| `email_unavailable` | 503 | `permanent_internal` | Email is temporarily unavailable. | n.a. | Verification email could not be sent (`503`). Password reset hides the outcome and returns `202`. |
| `feature_disabled` | 403 | `permanent_internal` | This feature is not available right now. | n.a. | The feature's flag is off for this account (`403`). |
| `no_access` | 403 | `permanent_internal` | This account does not have access. | n.a. | A verified account that is not on the access list (`403`). |
| `provider_credits_exhausted` | 503 | `permanent_internal` | Something went wrong on our side. Try again later. | Yes | The model provider is out of credit or quota. |
| `clinician_detection_failed` | 502 | `permanent_internal` | Something went wrong on our side. Run again. | Yes | The clinician detection job failed. The session fails and refunds any held coding charge. |
| `email_unconfigured` | 503 | `permanent_internal` | Email is not configured. | n.a. | The mail provider key or the public web URL is missing. Logged by email delivery only; no response carries it. |
| `email_send_failed` | 503 | `permanent_internal` | The email could not be sent. | n.a. | The mail provider rejected or did not answer a send. Logged by email delivery only; no response carries it. |
| `auth_links_failed` | 503 | `permanent_internal` | The sign-in link could not be created. | n.a. | The sign-in provider could not create a verification or reset link. Logged by email delivery only; no response carries it. |
| `enqueue_failed` | 503 | `transient` | Run failed to start: could not queue it for processing. | n.a. | Eval could not queue the first scheduling round. |
| `configuration_error` | 500 | `permanent_internal` | The saved model configuration could not be used to run this unit. | n.a. | The Eval worker could not load or use the saved configuration. |
| `attempts_exhausted` | 500 | `permanent_internal` | The worker could not finish this unit within its allowed processing attempts. | n.a. | An Eval cell has reached its worker attempt limit. |
| `scheduler_error` | 503 | `transient` | The service could not safely start or check this unit after repeated attempts. | n.a. | An Eval cell exceeded its scheduler error budget. |

When the product worker handles a retryable failure, Cloud Tasks can retry it once. The worker records a terminal failure if it handles another failure on the final attempt. Permanent internal failures and input failures are terminal on the first attempt. If delivery attempts are exhausted without a worker recording the outcome, stale-session recovery settles the stuck work. [Worker retry policy](../../../onolys/api/src/onolys_api/tasks/runner.py) · [Stale-session recovery](../../../onolys/api/src/onolys_api/sessions/sweep.py)

An upload rejected by the file checks leaves no session: the session and its audio are deleted, and a status document with the code stays for 7 days. [Audio validation](../../../onolys/api/src/onolys_api/audio/validate.py)

## Where each code is raised

| Source | What it raises |
| --- | --- |
| [Request handlers](../../../onolys/api/src/onolys_api/utils/http.py) | Generic HTTP and validation errors: `unauthenticated`, `forbidden`, `not_found`, `method_not_allowed`, `conflict`, `body_too_large`, `unsupported_media_type`, `rate_limited`, `invalid_parameters`, `invalid_coded_span`, `request_rejected`, `internal_error` |
| [Session creation](../../../onolys/api/src/onolys_api/sessions/creation.py) and [coded-span check](../../../onolys/api/src/onolys_api/pipeline/engine.py) | `session_too_long`, `invalid_coded_span` before anything is stored or charged |
| [Audio validation](../../../onolys/api/src/onolys_api/audio/validate.py) | The audio file-check codes, then the recording-length and span checks, all before transcription |
| [Transcription](../../../onolys/api/src/onolys_api/transcription/transcribe.py) and [clinician detection](../../../onolys/api/src/onolys_api/pipeline/clinician_detection.py) | `no_speech`, `speakers_not_separated`, `transcription_failed`, `clinician_detection_failed` |
| [Failure mapping](../../../onolys/api/src/onolys_api/tasks/errors.py) | Turns an exception from a step into one code and category. STT setup `InputError` becomes `internal_error`; a run-stage `InputError` becomes `invalid_parameters` |
| [Usage](../../../onolys/api/src/onolys_api/usage/allowance.py) | `monthly_cap_reached`, `interview_cap_reached` |

## Changing a code

Add or change a code in all three places in the same change: the `ErrorCode` member (code, HTTP status, category, message, refund, `job_only`, `eval_error`, `log_only`), this table, and [`onolys/web/src/api/errorCodes.ts`](../../../onolys/web/src/api/errorCodes.ts). Regenerate the contracts after a change to the registry ([contract generation](../../contracts/README.md#generate-and-verify)). See [coding rule 23](../../rules/coding-rules.md).
