# Product API

**Audience:** API clients and web contributors.

A recording session starts with `POST /v1/sessions`. Request an audio upload target, send the bytes to its signed URL with the returned headers, then call the audio completion endpoint. For a prepared transcript, send it directly to the transcript endpoint. Save the change goal and confirm the clinician when needed. Read the session status until the report is ready.

## Endpoints

| Area | Method and path |
| --- | --- |
| Service status and limits | `GET /v1/healthz`, `GET /v1/upload-limits`, `GET /v1/usage` |
| Account email | `POST /v1/auth/email/verification`, `POST /v1/auth/email/password-reset` |
| Sessions | `GET /v1/sessions`, `POST /v1/sessions`, `GET /v1/sessions/{id}`, `DELETE /v1/sessions/{id}` |
| Recording | `GET /v1/sessions/{id}/audio`, `POST /v1/sessions/{id}/audio`, `POST /v1/sessions/{id}/audio/complete` |
| Transcript and speaker | `GET /v1/sessions/{id}/transcript`, `PUT /v1/sessions/{id}/transcript`, `GET /v1/sessions/{id}/speakers`, `POST /v1/sessions/{id}/speakers/confirm` |
| Change goal and rating card | `GET /v1/sessions/{id}/rating`, `PUT /v1/sessions/{id}/rating` |
| Runs and session controls | `GET /v1/sessions/{id}/runs`, `POST /v1/sessions/{id}/runs`, `GET /v1/runs/{run_id}`, `POST /v1/sessions/{id}/retry`, `POST /v1/sessions/{id}/cancel` |
| Reports | `GET /v1/sessions/{id}/reports`, `GET /v1/sessions/{id}/reports/{version}` |
| Practice interview | `GET /v1/scenarios`, `POST /v1/interviews`, `GET /v1/interviews/{id}`, `POST /v1/interviews/{id}/end` |

For operation-specific authentication, status codes, request bodies and error details, use the [generated OpenAPI contract](../../../onolys/api/openapi.json) and [API contracts guide](../../contracts/). The latter explains field paths and coded spans. A local source checkout also serves the OpenAPI description and Redoc at `/v1/openapi.json` and `/v1/docs`. [Local setup](../testing/local-setup.md)

On session creation, the optional `Idempotency-Key` can replay the same request for 24 hours. Reusing a key with a different body yields a conflict. Treat session and report identifiers as opaque. Use the error detail code to decide what to do next and keep the request ID when reporting a failure. [Session routes](../../../onolys/api/src/onolys_api/routes/sessions.py)
