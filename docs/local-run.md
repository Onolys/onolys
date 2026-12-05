# Run the app and eval on local code

**Audience:** contributors and coding agents.

Run the product app and the eval site on your own checkout with real model keys. Code edits show up without a deploy. One command starts everything:

```sh
scripts/local-dev.sh
```

The launcher is [`scripts/local-dev.sh`](../scripts/local-dev.sh). The emulator-only, no-key setup is in [Local product setup](onolys/testing/local-setup.md). The coding-agent skill that wraps the launcher is `.claude/skills/local-dev/SKILL.md`.

## What runs

| Piece | Folder | Port | Command |
| --- | --- | --- | --- |
| App API | [`onolys/api/`](../onolys/api/) | 8000 | `onolys/api/scripts/dev.sh` |
| App web | [`onolys/web/`](../onolys/web/) | 5173 | `npm run dev:local` |
| Eval backend | [`eval/backend/`](../eval/backend/) | 8001 | `uvicorn` through `uv run` |
| Eval web | [`eval/web/`](../eval/web/) | 5174 | `npm run dev` |

Modes: `scripts/local-dev.sh [all|app-only|eval-only] [--check] [--dry-run]`.

- `all` (default) starts the four pieces.
- `app-only` starts the app API and app web.
- `eval-only` starts the eval backend and eval web. It needs no Java and no emulators.
- `--check` runs the preflight only, then exits. `--dry-run` runs the preflight, then prints each process with its folder, command and environment. Key values print as `<redacted>`.
- Ctrl-C stops every piece.

Change a port with `API_PORT`, `WEB_PORT`, `EVAL_PORT` or `EVAL_WEB_PORT`. A busy port fails the preflight and names the variable to set.

## Before the first run

Run the preflight and fix what it names:

```sh
scripts/local-dev.sh --check
```

It checks these:

- **Tools.** `uv`, `node`, `npm`, `gcloud` and `curl` on the path. The app pieces also need Java and the Firebase CLI ([local product setup](onolys/testing/local-setup.md#prerequisites)).
- **Application Default Credentials (ADC).** Sign in with `gcloud auth application-default login`.
- **Quota project.** It must be `onolys-staging`: `gcloud auth application-default set-quota-project onolys-staging`.
- **Session bucket write access.** Real speech-to-text reads audio from `gs://`, so the app API uploads recordings to `gs://onolys-staging-sessions`. This is the only place the local app writes to the cloud. Your identity needs object create access there. Point `SESSION_BUCKET` at another bucket you can write to if needed.
- **Signing as the staging API service account.** The app API signs the upload URL for each recording through IAM as `api-staging@onolys-staging.iam.gserviceaccount.com` (`BLOB_SIGNER_EMAIL`), because a user login cannot sign by itself. Your identity needs `roles/iam.serviceAccountTokenCreator` on that service account (the `iam.serviceAccounts.signBlob` permission). Point `BLOB_SIGNER_EMAIL` at another service account you can sign as if needed. The launcher checks this for the app pieces only.
- **Datasets bucket read access.** Eval reads `gs://onolys-eval-datasets`. Point `DATASETS_BUCKET` at another bucket if needed. The launcher checks this only when it fetches a key from Secret Manager.
- **Speech-to-Text.** The ADC identity needs permission to call it.
- **Keys.** See the next section.

## Keys

The launcher needs four model keys, plus two eval-only values.

| Name | Used by |
| --- | --- |
| `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `TYPESAFE_API_KEY` | App API and eval backend |
| `ALLOWED_EMAILS`, `UID_HMAC_KEY` | Eval backend only |

The launcher reads them in this order:

1. **Repo-root `.env.local`.** Git ignores it. If it sets any of the four model keys, it must set all four. A partial set is an error, and the launcher does not fill the rest from Secret Manager. `ALLOWED_EMAILS` and `UID_HMAC_KEY` are optional here.
2. **Secret Manager in project `onolys-eval`**, for anything `.env.local` does not set. The launcher reads each value into the process environment only and never writes it to disk.

Example `.env.local` with every optional override (values are placeholders):

```sh
ANTHROPIC_API_KEY=your-key
GEMINI_API_KEY=your-key
OPENAI_API_KEY=your-key
TYPESAFE_API_KEY=your-key
ALLOWED_EMAILS=you@example.com
UID_HMAC_KEY=any-long-random-string
```

Secret Manager ids, if you rely on step 2: `anthropic-api-key-eval`, `gemini-api-key-eval`, `openai-api-key-eval`, `typesafe-api-key-eval`, `eval-allowed-emails-eval`, `uid-hmac-key-eval`.

Eval refuses to start when `ALLOWED_EMAILS` or `UID_HMAC_KEY` is in neither place. The app API never receives them.

The launcher never prints a key value. It does not source `.env.local` as a shell script: it reads `NAME=value` lines as data.

## What the launcher sets per piece

Each piece starts with its own environment, so a key or emulator setting from your shell cannot leak into the wrong process. `scripts/local-dev.sh --dry-run` prints the exact result.

| Piece | Sets | Removes | Inherits |
| --- | --- | --- | --- |
| App API | `ADAPTERS=real`, `RELOAD=1`, `SESSION_BUCKET`, `BLOB_SIGNER_EMAIL`, `PORT`, `APP_BASE_URL` | `ALLOWED_EMAILS`, `UID_HMAC_KEY` | the four model keys |
| App web | `VITE_API_BASE_URL` | the four model keys, `ALLOWED_EMAILS`, `UID_HMAC_KEY`, `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_APP_ID` | nothing secret |
| Eval backend | `ENV`, `GCP_PROJECT`, `AUTH_PROJECT`, `REGION`, `DATASETS_BUCKET`, `MAX_PER_PROVIDER`, `DEFAULT_PRESET`, `ROUTES_FILE`, `PROD_ROUTES_FILE`, `PRICES_FILE`, `TASKS_QUEUE`, `TASKS_SA`, `WORKER_URL`, `TASKS_OIDC_AUDIENCE`, `FAKE_BLOB_DIR`, `FAKE_BLOB_BASE_URL`, `LITELLM_LOCAL_MODEL_COST_MAP`, `CORS_ORIGINS` | `FIRESTORE_EMULATOR_HOST`, `FIREBASE_AUTH_EMULATOR_HOST`, `SESSION_BUCKET`, `GIT_SHA` | the four model keys, `ALLOWED_EMAILS`, `UID_HMAC_KEY` |
| Eval web | `VITE_EVAL_API_URL`, `VITE_EVAL_LOG_PROJECT`, `VITE_EVAL_WORKER_SERVICE`, `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_APP_ID` | the four model keys, `ALLOWED_EMAILS`, `UID_HMAC_KEY` | nothing secret |

Why removals matter: the app web keeps its own Firebase settings from [`onolys/web/.env.stack`](../onolys/web/.env.stack), so the eval Firebase values must not reach it. The eval backend must talk to real Firestore, so emulator settings and the app session bucket are removed. Web pieces never need a secret, so the launcher also removes the secrets from `npm ci` when it installs their dependencies.

Eval web gets its four Firebase values at start from the Firebase Management API, using your ADC. They are public web config, held in shell variables and never written to disk. Vite lets a process variable beat `eval/web/.env.local`, so they win over that file.

## Run each piece by hand

Use this when you do not want the launcher. Run each block from the repository root in its own terminal, with the model keys exported in that shell. The launcher also fetches the eval Firebase values for you; by hand, set them yourself from the eval Firebase web app settings.

**App API** (also starts the Firebase Auth and Firestore emulators):

```sh
ADAPTERS=real RELOAD=1 SESSION_BUCKET=onolys-staging-sessions \
  BLOB_SIGNER_EMAIL=api-staging@onolys-staging.iam.gserviceaccount.com PORT=8000 \
  APP_BASE_URL=http://localhost:5173 \
  env -u ALLOWED_EMAILS -u UID_HMAC_KEY onolys/api/scripts/dev.sh
```

**App web:**

```sh
cd onolys/web
npm ci
env -u ANTHROPIC_API_KEY -u GEMINI_API_KEY -u OPENAI_API_KEY -u TYPESAFE_API_KEY \
  -u ALLOWED_EMAILS -u UID_HMAC_KEY \
  VITE_API_BASE_URL=http://127.0.0.1:8000/v1 \
  npm run dev:local -- --port 5173 --strictPort
```

**Eval backend** (export `ALLOWED_EMAILS` and `UID_HMAC_KEY` too):

```sh
env -u FIRESTORE_EMULATOR_HOST -u FIREBASE_AUTH_EMULATOR_HOST -u SESSION_BUCKET -u GIT_SHA \
  ENV=local GCP_PROJECT=onolys-eval AUTH_PROJECT=onolys-eval REGION=us-central1 \
  DATASETS_BUCKET=onolys-eval-datasets MAX_PER_PROVIDER=2 DEFAULT_PRESET=default \
  ROUTES_FILE="$PWD/onolys/infra/staging/routes.yaml" \
  PROD_ROUTES_FILE="$PWD/onolys/infra/prod/routes.yaml" \
  PRICES_FILE="$PWD/onolys/infra/prices.yaml" \
  TASKS_QUEUE=local-unused TASKS_SA=local-unused@localhost.invalid \
  WORKER_URL=http://127.0.0.1:8001 TASKS_OIDC_AUDIENCE=http://127.0.0.1:8001 \
  FAKE_BLOB_DIR="$(mktemp -d)" FAKE_BLOB_BASE_URL=http://127.0.0.1:8001 \
  LITELLM_LOCAL_MODEL_COST_MAP=True CORS_ORIGINS=http://localhost:5174 \
  uv run --package onolys-eval-backend uvicorn --factory onolys_eval_backend.app:create_app \
    --host 127.0.0.1 --port 8001
```

**Eval web:**

```sh
cd eval/web
npm ci
env -u ANTHROPIC_API_KEY -u GEMINI_API_KEY -u OPENAI_API_KEY -u TYPESAFE_API_KEY \
  -u ALLOWED_EMAILS -u UID_HMAC_KEY \
  VITE_EVAL_API_URL=http://127.0.0.1:8001 VITE_EVAL_LOG_PROJECT=onolys-eval \
  VITE_EVAL_WORKER_SERVICE=onolys-worker-eval \
  VITE_FIREBASE_API_KEY=... VITE_FIREBASE_AUTH_DOMAIN=... \
  VITE_FIREBASE_PROJECT_ID=... VITE_FIREBASE_APP_ID=... \
  npm run dev -- --port 5174 --strictPort
```

## Run the app and eval together

`scripts/local-dev.sh all` runs both. They do not share a database: the app API uses local Firebase emulators, and the eval backend uses real Firebase in `onolys-eval`. Open the app at `http://localhost:5173` and eval at `http://localhost:5174`.

Eval runs started here write to the real shared `onolys-eval` Firestore, the same database the deployed eval site uses. The backend names them with a `[local]` prefix, so look for `[local] ...` in History and delete or ignore them as needed.

## Reload behavior

| Piece | After you edit code |
| --- | --- |
| App API | Reloads by itself. Uvicorn watches `onolys/api/src`, `onolys/engine/src` and `onolys/infra`, and reacts to `.py`, `.yaml` and `.md` changes. This covers prompts and engine config. |
| App web, eval web | Vite hot reload. |
| Eval backend | No reload. Restart it (Ctrl-C and rerun the launcher, or rerun the command). The backend imports the repo sources directly, so a restart picks up prompt, config and metric edits. |

Restarting the eval backend ends any eval run that is still in progress, because runs execute inside the backend process. Wait for runs to finish before restarting.
