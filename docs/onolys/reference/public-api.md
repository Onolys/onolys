# Product API

**Audience:** API clients and web contributors.

A recording session starts with `POST /v1/sessions`. Request an audio upload target, send the bytes to its signed URL with the returned headers, then call the audio completion endpoint. For a prepared transcript, send it directly to the transcript endpoint. Save the change goal and confirm the clinician when needed. Read the session status until the report is ready.

## Endpoints

| Area | Method and path |
| --- | --- |
| Service status and limits | `GET /v1/healthz`, `GET /v1/upload-limits`, `GET /v1/usage` |
| Feature flags | `GET /v1/me` |
| Account email | `POST /v1/auth/email/verification`, `POST /v1/auth/email/password-reset` |
| Sessions | `GET /v1/sessions`, `POST /v1/sessions`, `GET /v1/sessions/{id}`, `DELETE /v1/sessions/{id}` |
| Recording | `GET /v1/sessions/{id}/audio`, `POST /v1/sessions/{id}/audio`, `POST /v1/sessions/{id}/audio/complete` |
| Transcript and speaker | `GET /v1/sessions/{id}/transcript`, `PUT /v1/sessions/{id}/transcript`, `GET /v1/sessions/{id}/speakers`, `POST /v1/sessions/{id}/speakers/confirm` |
| Change goal and rating card | `GET /v1/sessions/{id}/rating`, `PUT /v1/sessions/{id}/rating` |
| Runs and session controls | `GET /v1/sessions/{id}/runs`, `POST /v1/sessions/{id}/runs`, `GET /v1/runs/{run_id}`, `POST /v1/sessions/{id}/retry`, `POST /v1/sessions/{id}/cancel` |
| Reports | `GET /v1/sessions/{id}/reports`, `GET /v1/sessions/{id}/reports/{version}` |
| Practice interview | `GET /v1/scenarios`, `POST /v1/interviews`, `GET /v1/interviews/{id}`, `POST /v1/interviews/{id}/end` |

## Monthly allowance

Coding sessions and practice interviews have separate monthly allowances, counted per UTC calendar month and reset on the 1st. Defaults are `SESSION_CAP_MONTH` and `AI_CAP_MONTH`; a user document can override them with `limits.<kind>.month`. `GET /v1/usage` (`getUsage`) returns `{ "eval": { "month": Period }, "interview": { "month": Period } }`, where a `Period` has `used`, `cap` and `resets_at`.

A coding session is charged when its input is submitted: `POST /v1/sessions/{id}/audio/complete` or `PUT /v1/sessions/{id}/transcript`. At the cap the request answers `429 monthly_cap_reached` with the period `month` and the reset date. A practice interview is charged when it is created; at the cap `POST /v1/interviews` answers `429 interview_cap_reached`. The charge is given back when the session fails for a system reason, when an upload file check rejects the file (`audio_unreadable`, `unsupported_audio`, `audio_too_large`, `audio_too_long`), when queueing fails, and when the stale-session sweep fails it. It is not given back for `no_speech`, cancel, delete, or a report that was published while its tips failed. A run costs its `n_runs` units: `POST /v1/sessions/{id}/runs` with a bigger `n_runs` than the submit charges the difference and answers 429 `monthly_cap_reached` at the cap, writing nothing. `POST /v1/sessions/{id}/retry` charges a refunded session again for the units of the run it re-runs; at the cap it answers 429 and the session stays failed. An interview that ends or is abandoned under `AI_ABANDON_COUNT_SECONDS` is refunded. [Usage route](../../../onolys/api/src/onolys_api/routes/usage.py) · [Charge code](../../../onolys/api/src/onolys_api/usage/charge.py)

## Feature flags

`GET /v1/me` (`getMe`) returns which optional features are on for the caller:

```json
{ "flags": { "ai_interview": true } }
```

Every registered flag is always present. It also works for a user whose email is not verified yet; that user gets the global or default value, never a per-user override. A failure to read a flag never produces a 5xx: the code default applies.

A switched-off feature answers `403` with the error code `feature_disabled` (the message does not name the flag). `GET /v1/scenarios` and `POST /v1/interviews` are gated by `ai_interview`. These stay open so an interview already in progress can finish: `GET /v1/interviews/{id}`, `POST /v1/interviews/{id}/end` and the `/v1/voice/{id}` websocket. The web app uses `/v1/me` only to show or hide the feature; the API enforces the flag. [How flags are set](configuration.md#feature-flags) · [Me route](../../../onolys/api/src/onolys_api/routes/me.py) · [Flag gate](../../../onolys/api/src/onolys_api/flags/deps.py)

For operation-specific authentication, status codes, request bodies and error details, use the [generated OpenAPI contract](../../../onolys/api/openapi.json) and [API contracts guide](../../contracts/). The latter explains field paths and coded spans. A local source checkout also serves the OpenAPI description and Redoc at `/v1/openapi.json` and `/v1/docs`. [Local setup](../testing/local-setup.md)

On session creation, the optional `Idempotency-Key` can replay the same request for 24 hours. Reusing a key with a different body yields a conflict. Treat session and report identifiers as opaque. Use the error detail code to decide what to do next and keep the request ID when reporting a failure. [Session routes](../../../onolys/api/src/onolys_api/routes/sessions.py)
