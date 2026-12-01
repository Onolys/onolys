# Architecture

High-level design: how the system fits together. This is the one design doc; there are no ADRs (coding rule 13). Update it when the design changes.

**Audience:** everyone.

Onolys codes a session against MITI 4.2.1 and returns a report with tips. It has a web app, a public API with a background worker and a voice service, one engine package, and Terraform infrastructure. The evaluation site lives in a separate repo.

```
onolys/web/ --/v1--> onolys/api/ (api | worker | combined) --> onolys/engine/ (onolys_engine)
                |   `-- voice service (SERVICE_MODE=voice) --> Gemini Live
                `-- Firestore, Cloud Storage, Cloud Tasks, speech-to-text
onolys/infra/ (Terraform: one root, staging + prod projects)
```

## Layout

| Path | What it is |
|---|---|
| [`onolys/web/`](../onolys/web/README.md) | React + TypeScript app |
| [`onolys/api/`](../onolys/api/README.md) | `onolys_api`: public `/v1` API, worker, voice service |
| [`onolys/engine/`](../onolys/engine/README.md) | `onolys_engine`: the MITI engine |
| [`onolys/infra/`](../onolys/infra/README.md) | Terraform for GCP, two environments |
| [`docs/`](README.md) | This documentation |

## Web app: `onolys/web/`

A React + TypeScript app. It talks to the api on the same origin (`/v1`), listens to session status in Firestore, and renders the report. It validates nothing about MITI itself; the api and engine own the report shape.

Product and eval tables use the shared design-system table. Cells wrap, and narrow viewports stack rows with visible column labels. The native table keeps column and row-group associations across both layouts.

## API: `onolys/api/` (`onolys_api`)

[`onolys/api/`](../onolys/api/README.md) serves the public `/v1` API ([reference](reference/public-api.md), [schemas](contracts/)). One image, one codebase; `SERVICE_MODE` picks the role (`onolys/api/src/onolys_api/app.py`):

| Mode | Job |
|---|---|
| `api` | HTTP API only |
| `worker` | Runs queued steps (Cloud Tasks) |
| `combined` | Both in one process (local, tests) |
| `voice` | AI practice interview relay (WebSocket) |

A session goes: create, upload audio, validate, transcribe, confirm speakers, run, report. Pipeline code is in `onolys/api/src/onolys_api/pipeline/`, speech-to-text in `transcription/`, auth (Identity Platform ID tokens or API keys) in `auth/`. Data is in Firestore and Cloud Storage.

Reissuing a recording upload replaces the active reservation in a Firestore transaction. Cleanup removes only the staged object for the upload ID that transaction replaced. Validation and session deletion sweep the staging prefix. A bucket lifecycle rule expires leftover uploads.

The web uploader requests a fresh URL after a temporary transfer or target request failure, up to two automatic retries. It also replaces an expired signed target. A permanent rejection shows an error, and cancellation stops the upload. If live session status cannot be read, the web app polls the session API while it reconnects the Firestore listener.

Each evaluation delivery claims a numbered attempt. Its Firestore transactions check the owned session and the current running attempt before writing progress or changing the run. A delivery that loses its claim acknowledges the task without changing the newer attempt's records or charge.

A successful publication commits the report, completed run, status mirror, and slot release together. The worker stages artifacts under a unique directory within the run's storage prefix and records the accepted directory on the run. A rejected publication removes its own staged files. Terminal failures commit the run and session errors together with the slot release and any refund.

The voice package is `onolys/api/src/onolys_api/voice/` (`provider.py` the Gemini Live provider, `relay.py` the relay, `service.py` the service and interview routes). It runs as its own Cloud Run service.

## Engine: `onolys/engine/` (`onolys_engine`)

[`onolys/engine/`](../onolys/engine/README.md) is a Python package with MITI 4.2.1 built in. `Engine.load(name)` loads an evaluation and `run` takes a transcript and returns a report.

| Part | Job |
|---|---|
| `src/onolys_engine/steps/` | Registered pipeline steps (segment, code, globals, tips, score, report) |
| `src/onolys_engine/evaluations/` | Pipelines with prompts, schemas and fixtures: `miti`, `oneshot-single`, `oneshot-split` |
| `src/onolys_engine/protocols/miti-4.2.1/` | Manual definitions, counting rules, caps, summary formulas |
| `src/onolys_engine/llm/` | Model routes, structured replies, LiteLLM and replay clients |
| `src/onolys_engine/scoring/`, `report/` | Counting, quote location, provenance, report models |

Models propose; code checks quotes against the transcript and computes the scores. Changes are listed in the [engine CHANGELOG](../onolys/engine/src/onolys_engine/CHANGELOG.md).

## Infrastructure: `onolys/infra/`

GCP with Terraform, staging and prod: [reference/infra.md](reference/infra.md).

## Evaluation

The evaluation site and its datasets live in `eval/` of this repo. It calls the public API and imports `onolys_engine`.

## Decisions

Why the design is the way it is. Each section is one former ADR.

### Public `/v1` API contract (was ADR 0020)

- The FastAPI models generate `onolys/api/openapi.json` (`python -m onolys_api.openapi`); it is committed and CI fails on a diff. `docs/contracts/public/*.schema.json` are generated from the same models (`python -m onolys_api.contracts`) and checked the same way.
- Every operation has a fixed camelCase `operationId`; path ids are `{id}`, `{run_id}`, `{version}`.
- Every operation lists its error statuses as one `ErrorResponse`; `details[]` has optional `field` and `issue`, paths only, never card content.
- A local or test service run from the source checkout serves `GET /v1/openapi.json` and `GET /v1/docs` (Redoc) without authentication. Redoc is loaded from the source checkout, and the API wheel and image exclude the docs router and assets. The quickstart is a script in the OpenAPI description and a test runs it.
- `Idempotency-Key` is declared on `POST /sessions` only.

### Web app hosting and privacy (was ADR 0021)

- Firebase Hosting serves `onolys/web/dist`; `/v1/**` is rewritten to Cloud Run before the `**` fallback, so the API needs no CORS. `onolys/web/firebase.json` has one hosting entry per target.
- A strict CSP allows only the known hosts (API, Auth, Firestore, Cloud Storage, Google sign-in); no inline styles or scripts.
- No analytics, and no `localStorage`, `sessionStorage`, IndexedDB or cookies for session data. Vitest tests (CSP helper in `onolys/web/tests/helpers/csp.ts`) assert the rewrite order, CSP and headers.
- The mock service worker is for `dev:mock` only and is kept out of `dist/`.

### Infrastructure: one GCP project per environment, Terraform (was ADR 0022)

- Terraform with state in GCS, run locally with ADC. Two environments, each in its own GCP project (prod `onolys`, staging `onolys-staging`) with its own `(default)` Firestore database, bucket, queue, service accounts and secrets. One Terraform root (`onolys/infra/`) with `prod/` and `staging/` environment directories, run via `onolys/infra/tf.sh <env>`.
- Region `us-central1`, except speech-to-text in the `us` multi-region (Chirp 3). No data-residency claim is made.
- Same-origin API through Hosting rewrites. Deploys use Workload Identity Federation, one deployer service account per environment; prod trusts only the `production` GitHub environment.
- Prod promotion reuses the image digest that ran in staging after manual approval; rollback dispatches `deploy-prod` with an earlier version.
- No backups or PITR (so "delete removes everything" holds); prod DB delete-protection is on. Secret values are seeded by script, never in Terraform state. Failures alert by email.

### AI practice interview: Gemini Live via server-side relay (was ADR 0024)

- Gemini is an owner-approved exception to the Claude-only rule, for the client voice only. Rating and evaluation stay on Claude.
- A server-side relay owns the persona prompt, hidden info, response rules and the 600 s clock, so the persona never reaches the browser.
- A separate Cloud Run service `onolys-voice-{env}` (`SERVICE_MODE=voice`); the browser connects straight to its `wss` URL because Hosting rewrites time out at 60 s.
- The relay checks `Origin` and verifies the Firebase ID token in the WebSocket subprotocol offer before upgrading. The relay stores the resumption handle so upstream drops and short client drops reconnect.

### MITI-only lean engine (was ADR 0025)

- One engine with MITI 4.2.1 hardcoded: definitions, prompts, fixtures, report schema, routes. No pluggable protocol packs.
- Run stages are coding, tips and assembly; the rating endpoints stay but a run does not compare the rating card.
- Everything older (extra engines, protocol packs, the old admin review UI, ADRs 0001-0016) was deleted. The archive tag `iaudit-archive` (commit `1cc7321`) holds the last commit with all of it.

### Superseded

- ADR 0017 (uv workspace, shared `onolys_core`, route registry): the shared core and the per-engine workspace members are gone; there is one `onolys/engine/` package.
- ADR 0018 (protocol packs as data, three code hooks): dropped; MITI is a fixed file set in the engine.
- ADR 0019 (evaluation engine, concern suppression): dropped with the evidence, protocol and clinician engines.
- ADR 0023 (admin deployment and auth): dropped; the admin site and backend are retired.

More: [implementation/](implementation/), [testing/](testing/).
