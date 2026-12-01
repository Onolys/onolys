# Local setup and live verification

Set up every component, run the app locally, and work through the owner live checks.

**Audience:** contributors and the repository owner.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) and Python 3.12 (`requires-python = ">=3.12,<3.13"`).
- Node and npm. CI uses Node 22; the repo pins no other version.
- For live runs, a provider key that LiteLLM reads. The default models are Google Gemini (`GEMINI_API_KEY`) ([configuration](../reference/configuration.md)). Stub modes need no key.

## One-time setup

```bash
uv sync --all-packages        # from the repo root
(cd onolys/web && npm ci)
```

Run the app with the [main app setup](#main-app-web--api); the API alone also has [`onolys/api/scripts/dev.sh`](../../onolys/api/scripts/dev.sh).

Git ignores local `.env` and `.env.*` files throughout the repository. The checked-in [API example](../../onolys/api/.env.example), [web example](../../onolys/web/.env.example) and [public emulator settings](../../onolys/web/.env.stack) are available as references. Put credentials in a local environment file or the shell. Deployed credentials use Secret Manager.

## Checks

Test suites run in CI, not locally ([infra rules](../rules/infra-rules.md), rule 2); see [running-tests.md](running-tests.md) for the CI job per suite. Fast static checks are fine locally:

```bash
uv run --package onolys-engine ruff check onolys/engine
(cd onolys/web && npm run typecheck && npm run lint)
```

## Owner live checks

These need a key, spend money and are not run by agents.

- [ ] **b. Engine live check.** `set -a; . ~/.config/onolys/keys.env; set +a`, then `uv run --package onolys-engine python onolys/engine/tools/live_check.py --preset <p>`. It runs the synthetic fixtures against the limits in `fixtures/thresholds.yaml` and checks that tips quote the transcript. Note the cost. A deliberate manual run: it needs real keys, so CI cannot run it.
- [ ] **c. Live provider tests.** `uv run --package onolys-engine pytest onolys/engine -m live -s` (needs keys; manual for the same reason).
- [ ] **d. Refresh golden fixtures (only if prompts changed).** Regenerate them offline with `onolys/engine/tools/regen_goldens.py` (see [onolys/engine/README.md](../../onolys/engine/README.md#tests-and-checks)), commit only synthetic fixtures, and let CI (`engine` job) confirm the replay.
- [ ] **e. End to end.** Run the main app (below), upload a short recording, confirm speakers, and read the report and tips.

Then the rest of [pre-release-checklist.md](pre-release-checklist.md).

## Claude Code skills (thepass)

Open this repo in Claude Code and trust the folder: it prompts to install the `thepass` marketplace and plugin (declared in `.claude/settings.json`).

Manual fallback:

```
/plugin marketplace add tejitpabari99/thepass
/plugin install thepass@thepass
```

## Main app (web + api)

Applies to `onolys/web/` and `onolys/api/`. Needs node 22, `uv`, java 21. Install: `(cd onolys/web && npm ci)` and `uv sync --all-packages` from the repo root.

**Mode A: web mock (MSW + fake auth).** `cd onolys/web && npm run dev:mock` serves `http://localhost:5173` with the API in-browser. No backend or login: sign up with any email and password (auto-verified, in memory, lost on reload).

**Mode B: Firestore emulator + api (stub adapters) + web live.** For running the app by hand, not for running tests (tests run in CI). Real Firebase Auth cannot run locally (no Auth emulator wiring), so use `AUTH_MODE=fake` on the api (`Bearer test:<uid>`) and `VITE_AUTH_MODE=fake` on the web. Open the app as `localhost`, not `127.0.0.1` (api CORS).

Terminal 1, Firestore emulator on port 8080, from the repo root.

```bash
npx -y firebase-tools@15.37.0 emulators:start --config onolys/firebase/firebase.json --only firestore --project demo-onolys
```

Terminal 2, api on port 8000 (`mkdir -p /tmp/onolys-blobs` first; env vars are in `onolys/api/.env.example`):

```bash
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 ENV=local SERVICE_MODE=combined AUTH_MODE=fake ADAPTERS=stub \
GCP_PROJECT=demo-onolys AUTH_PROJECT=demo-onolys FIRESTORE_DATABASE='(default)' \
APP_BASE_URL=http://localhost:5173 CORS_ORIGINS=http://localhost:5173 FAKE_BLOB_DIR=/tmp/onolys-blobs FAKE_BLOB_BASE_URL=http://127.0.0.1:8000 \
uv run --package onolys-api uvicorn --factory onolys_api.app:create_app --host 127.0.0.1 --port 8000
```

Without `FIRESTORE_EMULATOR_HOST`, `ENV=local` uses the in-memory FakeRepo. Combined mode runs the worker in-process with stub STT and the fake engine adapter.

Terminal 3, web live on port 5173 (no vite proxy, hence the absolute API URL):

```bash
cd onolys/web && VITE_USE_MOCKS=false VITE_AUTH_MODE=fake VITE_API_BASE_URL=http://127.0.0.1:8000/v1 \
VITE_FIRESTORE_EMULATOR=127.0.0.1:8080 VITE_FIREBASE_PROJECT_ID=demo-onolys VITE_FIRESTORE_DATABASE='(default)' \
npm run dev:live
```

Check: `GET :8000/v1/healthz` returns `{"status":"ok",...}`; `GET /v1/sessions` with `Authorization: Bearer test:alice` returns an empty list.

Not available locally: real auth, real STT/LLM (stub adapters; `ADAPTERS=real` needs GCP creds), the voice relay websocket, the Hosting `/v1` rewrite. The audio `validate` step needs ffmpeg/ffprobe on PATH.

For Playwright E2E, see the [test README](../../onolys/web/tests/e2e/README.md). Screenshots only with `E2E_SHOTS=1`.

## Eval Firebase

The [product config](../../onolys/firebase/firebase.json) and [eval config](../../eval/firebase.json) both use port 8080 for Firestore and 9099 for Auth. Run one emulator stack at a time. Run eval Firebase deploy commands from `eval/`, where its `firebase.json` resolves the Hosting directory `web/dist`.
