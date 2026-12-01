# Local product setup

**Audience:** contributors.

Run the API and web app against local Firebase emulators. The local API uses fixture providers, a local blob store and an in-process task queue.

## Prerequisites

Install Python 3.12 with uv, Node.js 22 with npm, Java 21, curl and ffmpeg. The quickstart also needs jq. Install the Firebase CLI using the repository pin. Run this command from the repository root. [Firebase CLI pin](../../../.github/firebase-tools-version) · [API launcher](../../../onolys/api/scripts/dev.sh) · [CI tool setup](../../../.github/actions/setup-emulators/action.yml)

```sh
npm install --global "firebase-tools@$(cat .github/firebase-tools-version)"
```

## Run web and API together

In the first terminal, start the API. It starts the Auth and Firestore emulators if they are unavailable. Its default base URL is `http://127.0.0.1:8000/v1`.

```sh
onolys/api/scripts/dev.sh
```

In a second terminal, install the web dependencies and start stack mode.

```sh
cd onolys/web
npm ci
npm run dev:local
```

Open the local web URL printed by Vite. Stack mode connects to the loopback API, Auth emulator on port 9099, and Firestore emulator on port 8080. [Web stack settings](../../../onolys/web/.env.stack)

## API quickstart

Run the preflight or the local scripted quickstart from the repository root. The quickstart uses an emulator account and a synthetic recording, exercises the API through report readiness, and stops its local services when it exits.

```sh
onolys/api/scripts/dev.sh --check
onolys/api/scripts/dev.sh --quickstart
```

For CI and owner-operated release checks, see [running the tests](running-tests.md) and the [pre-release checklist](pre-release-checklist.md).
