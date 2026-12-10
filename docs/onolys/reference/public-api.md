# Product API

**Audience:** API clients and web contributors.

A recording session starts with `POST /v1/sessions`. Save a final change goal through the rating endpoint, which returns `422 rating_invalid` for a missing or invalid goal on a final card. Request an audio upload target, send the bytes to its signed URL with the returned headers and call the audio completion endpoint. Without a final change goal, audio completion returns `409 change_goal_required` before charging or queueing validation. Onolys transcribes the recording, identifies the clinician in a separate task, then queues scoring. Read the session status until the report is ready. The transcript endpoint returns the saved transcript after transcription and includes the clinician assignment once detection finishes.

## Endpoints

| Area | Method and path |
| --- | --- |
| Service status and limits | `GET /v1/healthz`, `GET /v1/upload-limits`, `GET /v1/usage` |
| Feature flags | `GET /v1/me` |
| Account email | `POST /v1/auth/email/verification`, `POST /v1/auth/email/password-reset` |
| Sessions | `GET /v1/sessions`, `POST /v1/sessions`, `GET /v1/sessions/{id}`, `DELETE /v1/sessions/{id}` |
| Recording | `GET /v1/sessions/{id}/audio`, `POST /v1/sessions/{id}/audio`, `POST /v1/sessions/{id}/audio/complete` |
| Transcript | `GET /v1/sessions/{id}/transcript` |
| Change goal and rating card | `GET /v1/sessions/{id}/rating`, `PUT /v1/sessions/{id}/rating` |
| Runs and session controls | `GET /v1/sessions/{id}/runs`, `GET /v1/runs/{run_id}`, `POST /v1/sessions/{id}/cancel` |
| Reports | `GET /v1/sessions/{id}/reports`, `GET /v1/sessions/{id}/reports/{version}` |
| Practice interview | `GET /v1/scenarios`, `POST /v1/interviews`, `GET /v1/interviews/{id}`, `POST /v1/interviews/{id}/end` |

## Monthly allowance

Coding sessions and practice interviews have separate monthly allowances, counted per UTC calendar month and reset on the 1st. Defaults are `SESSION_CAP_MONTH` and `AI_CAP_MONTH`; a user document can override them with `limits.<kind>.month`. `GET /v1/usage` (`getUsage`) returns `{ "eval": { "month": Period }, "interview": { "month": Period } }`, where a `Period` has `used`, `cap` and `resets_at`.

A regular recording is charged when its upload is completed: `POST /v1/sessions/{id}/audio/complete`. At the cap the request answers `429 monthly_cap_reached` with `period: month`. A practice interview is charged when it is created. At the cap `POST /v1/interviews` answers `429 interview_cap_reached` with `period: month`. Get the reset date from `GET /v1/usage`. A failed session refunds the charge unless the error is `no_speech` or its code is absent from the registry. A rejected upload also refunds the charge. A short interview refunds its interview unit. A failed session is final: the client uploads again, which is a new submit. [Usage](../concepts/usage.md) explains the refund rule and [error codes](error-codes.md) lists the refund for each code. [Usage route](../../../onolys/api/src/onolys_api/routes/usage.py) · [Allowance code](../../../onolys/api/src/onolys_api/usage/allowance.py)

## Feature flags

`GET /v1/me` (`getMe`) returns which optional features are on for the caller:

```json
{ "flags": { "ai_interview": true, "app_access": true, "coding_miti": true } }
```

Every registered flag is always present, and every flag is off unless its document turns it on. `GET /v1/me` always answers `200`, even for an account without access, so the web app can tell "no access" from "signed out". It also works for a user whose email is not verified yet; that user gets the global values only, never a list match. A failure to read a flag never produces a 5xx: the flag reads as off.

`app_access` gates the whole API. A verified user without it gets `403` with the error code `no_access` from every authenticated route except `GET /v1/me`. `coding_miti` gates `POST /v1/sessions`. `ai_interview` gates `GET /v1/scenarios` and `POST /v1/interviews`. A switched-off feature answers `403` with the error code `feature_disabled` (the message does not name the flag). These stay open so an interview already in progress can finish: `GET /v1/interviews/{id}`, `POST /v1/interviews/{id}/end` and the `/v1/voice/{id}` websocket. The web app uses `/v1/me` only to show or hide features; the API enforces the flags. [How flags are set](configuration.md#feature-flags) · [Me route](../../../onolys/api/src/onolys_api/routes/me.py) · [Flag gate](../../../onolys/api/src/onolys_api/flags/deps.py) · [Access check](../../../onolys/api/src/onolys_api/auth/deps.py)

For operation-specific authentication, status codes, request bodies and error details, use the [generated OpenAPI contract](../../../onolys/api/openapi.json) and [API contracts guide](../../contracts/). The latter explains error details and coded spans. A local source checkout also serves the OpenAPI description and Redoc at `/v1/openapi.json` and `/v1/docs`. [Local setup](../testing/local-setup.md)

`GET /v1/sessions/{id}/reports/{version}` returns the first `show` tips of the stored report, for example the first 3 when `show: 3`. The engine keeps more (`keep: 7`) so the stored report holds the full pool, but the API trims `report.tips` when it serves it. `show` is set on the tips step in the evaluation's `pipeline.yaml`. [Report route](../../../onolys/api/src/onolys_api/routes/runs.py) · [Pipeline config](../../../onolys/engine/src/onolys_engine/config/evaluations/miti/pipeline.yaml)

A `coded_span` in milliseconds that covers more than 25 minutes is refused at session creation with `422 session_too_long`, before anything is stored or charged. On session creation, the optional `Idempotency-Key` can replay the same request for 24 hours. Reusing a key with a different body yields a conflict. Treat session and report identifiers as opaque. Use the error detail code to decide what to do next ([every code](error-codes.md)) and keep the request ID when reporting a failure. A run or step fails with `provider_credits_exhausted` when the model provider is out of credit. After credits are restored, start a new session. [Session routes](../../../onolys/api/src/onolys_api/routes/sessions.py)
