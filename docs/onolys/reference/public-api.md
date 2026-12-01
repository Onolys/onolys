# Product API

**Audience:** API clients and web contributors.

A recording session starts with `POST /v1/sessions`. Request an audio upload target, send the bytes to its signed URL with the returned headers, then call the audio completion endpoint. For a prepared transcript, send it directly to the transcript endpoint. Save the change goal and confirm the clinician when needed. Read the session status until the report is ready.

## Endpoints

Paths in the table are relative to `/v1`.

| Area | Method and path |
| --- | --- |
| Service status and limits | `GET /healthz`, `GET /upload-limits`, `GET /usage` |
| Account key | `GET /api-key`, `POST /api-key`, `DELETE /api-key` |
| Account email | `POST /auth/email/verification`, `POST /auth/email/password-reset` |
| Sessions | `GET /sessions`, `POST /sessions`, `GET /sessions/{id}`, `DELETE /sessions/{id}` |
| Recording | `GET /sessions/{id}/audio`, `POST /sessions/{id}/audio`, `POST /sessions/{id}/audio/complete` |
| Transcript and speaker | `GET /sessions/{id}/transcript`, `PUT /sessions/{id}/transcript`, `GET /sessions/{id}/speakers`, `POST /sessions/{id}/speakers/confirm` |
| Change goal and rating card | `GET /sessions/{id}/rating`, `PUT /sessions/{id}/rating` |
| Runs and session controls | `GET /sessions/{id}/runs`, `POST /sessions/{id}/runs`, `GET /runs/{run_id}`, `POST /sessions/{id}/retry`, `POST /sessions/{id}/cancel` |
| Reports | `GET /sessions/{id}/reports`, `GET /sessions/{id}/reports/{version}` |
| Practice interview | `GET /scenarios`, `POST /interviews`, `GET /interviews/{id}`, `POST /interviews/{id}/end` |

For operation-specific authentication, status codes, request bodies and error details, use the [generated OpenAPI contract](../../../onolys/api/openapi.json) and [API contracts guide](../../contracts/). The latter explains field paths and coded spans. A local source checkout also serves the OpenAPI description and Redoc at `/v1/openapi.json` and `/v1/docs`. [Local setup](../testing/local-setup.md)

On session creation, the optional `Idempotency-Key` can replay the same request for 24 hours. Reusing a key with a different body yields a conflict. Treat session and report identifiers as opaque. Use the error detail code to decide what to do next and keep the request ID when reporting a failure. [Session routes](../../../onolys/api/src/onolys_api/sessions/routes.py)
