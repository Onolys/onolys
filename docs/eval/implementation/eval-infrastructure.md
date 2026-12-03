# Eval infrastructure

Audience: contributors and deployment maintainers.

An eval launch starts at the public Cloud Run backend, `onolys-eval-backend-eval`. The backend pins its inputs in eval storage and queues work for the private `onolys-worker-eval` service. Both services run the same image digest. The separate eval Terraform root accepts only the [eval project](../../../eval/infra/variables.tf).

| Component | Ownership and behavior |
|---|---|
| Cloud Run, queues, buckets, identities and secret references | Terraform provisions the service shells, access and runtime settings. The deployment workflow releases the image and preserves the reviewed runtime configuration. |
| Firebase identity and Firestore | The web app uses the eval Firebase project. The server uses the default Firestore database. Firestore denies direct browser reads and writes. |
| Reference datasets | Both services can read the dedicated dataset bucket. With an external source bucket, its owner grants those runtime identities read access. |
| Upload and output blobs | The services write artifacts to the session bucket (`SESSION_BUCKET`). |
| Task identity | Cloud Tasks and the periodic Scheduler call the private worker using OIDC. The scheduler sweeps stale work. |
| Routing and pricing | Both services execute with the configured eval routes. The image includes the product production route file for the catalog label and the bundled price book for cost estimates. |

The default in-flight capacity is two cells per provider. Terraform points both services at `latest` for the email allowlist and UID HMAC key. It also points the worker at `latest` for its configured provider credentials. [Service configuration](../../../eval/infra/modules/environment/services.tf) · [Firestore rules](../../../eval/firebase/firestore.rules) · [Terraform root](../../../eval/infra/README.md)

## Why eval has its own data shape

An eval run codes the same transcript with many models and presets, compares each result with human (gold) labels, and limits how many calls each provider handles at once. A product session codes one transcript for one person. The two shapes differ, so eval stores its data in its own Firestore collections, in the eval project:

| Collection | Holds |
| --- | --- |
| `eval_uploads` | Private uploads (transcript or audio) and their validation and transcription state. |
| `eval_sessions` | Immutable imported inputs (content-addressed transcript and gold blobs) that runs pin. |
| `eval_runs` | One saved run per evaluation and model pair. |
| `eval_cells` | One unit of work: a session and a repeat within a run. |
| `eval_slots` | A lease per provider, so no more than `MAX_PER_PROVIDER` cells call one provider at once. |

Product session fields such as upload states, rating cards and usage caps do not apply here. The engine is the same code, so report content matches the product. Sources: [collection names](../../../eval/backend/src/onolys_eval_backend/constants.py), [slot leases](../../../eval/backend/src/onolys_eval_backend/scheduler/leases.py), [input pinning](../../../eval/backend/src/onolys_eval_backend/eval_sessions.py). For the product's collections, see the [data model](../../onolys/reference/data-model.md).

## Browser access

[Eval's Firestore rules](../../../eval/firebase/firestore.rules) deny every client read and write, so the browser never reads Firestore. The backend uses the Admin SDK, which skips rules. The eval web app is built with the backend's Cloud Run address (`VITE_EVAL_API_URL`) and calls it directly, so Hosting has no `/v1` rewrite and the backend allows the site's origins through `CORS_ORIGINS`. [Eval deploy build](../../../.github/workflows/eval-deploy.yml) · [Hosting policy](../../../scripts/ci/hosting_release.py)

## Authentication and allowlist

Two checks, in order:

| Check | Question | How |
| --- | --- | --- |
| Authentication | Who are you? | The backend verifies the Firebase ID token against the project in `AUTH_PROJECT`. |
| Authorization | May you come in? | The token's verified email must be on the list in the `ALLOWED_EMAILS` secret (`eval-allowed-emails-eval`). An empty list stops the service from starting. |

Eval has no self sign-up. An operator creates accounts with [`create-test-user.py`](../../../eval/infra/scripts/create-test-user.py). Terraform does not enable the Google sign-in provider; that is a console step ([comment in `identity.tf`](../../../eval/infra/identity.tf)). [Allowlist middleware](../../../eval/backend/src/onolys_eval_backend/allowlist.py) · [Secrets](../../onolys/reference/infra.md#secrets)

## Releases and logs

The eval release workflow verifies successful push CI for the exact current main commit and checks that the eval services are provisioned. It deploys Firestore rules and indexes and waits for the declared indexes to become ready before updating the worker and backend. The web build validates the API and Firebase settings without cloud deployment credentials. The Hosting publisher verifies the build artifact before releasing it with the reviewed Hosting policy and exact backend origin. The deployment jobs use the `eval` GitHub environment and the eval project's `deployer-eval` identity. Eval deploys without reviewer approval. [Eval release workflow](../../../.github/workflows/eval-deploy.yml) · [Deployer configuration](../../../eval/infra/deployer.tf)

The Firebase CLI version comes from [the repository pin](../../../.github/firebase-tools-version). Use the Terraform root's [plan and apply guide](../../../eval/infra/README.md#plan-and-apply) for owner-managed infrastructure. The release workflow and Terraform describe the authorized deployment steps and configuration.

The services write structured logs with allowlisted fields. For example, a failed enqueue records the eval run ID, the exception class and release commit. Provider messages and request metadata are filtered. The deployed server disables Uvicorn access logs. [Eval log policy](../../../eval/backend/src/onolys_eval_backend/logs.py), [shared privacy filter](../../../onolys/api/src/onolys_api/utils/log.py).

## CI and local checks

Run suites through [Eval CI](../../../.github/workflows/eval-ci.yml). It runs eval core and backend unit tests, shards backend integration under the Firestore and Auth emulators, runs browser tests under Auth, and verifies the generated browser contract. The emulator jobs use [the eval Firebase config](../../../eval/firebase/firebase.json) and the [Firebase CLI pin](../../../.github/firebase-tools-version).

From the repository root, run these static or help checks without using a live service.

```sh
uv sync --frozen --package onolys-eval-backend
uv run --no-sync --package onolys-eval-backend ruff check eval/backend
uv run --no-sync --package onolys-eval-backend pytest --help
npm --prefix eval/web ci --ignore-scripts
npm --prefix eval/web run typecheck
npm --prefix eval/web run lint
npm --prefix eval/web run gen:api -- --check
```

CI runs `pytest eval/core/tests -m "not live"` for the core package and selects emulator-backed backend tests using `-m emulator --strict-markers`. The browser job runs `npm test` under the Auth emulator. The [fixture replay guide](../../../eval/fixtures/compare/README.md) explains how its synthetic inputs exercise scheduler and Compare behavior.
