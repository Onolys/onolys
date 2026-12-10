# onolys-api

Public `/v1` API and job worker (`onolys_api`). One image supports `SERVICE_MODE=api|worker|combined|voice`.

For local development, use the [local launcher](#local-run-and-image).

## OpenAPI (committed contract)
Regenerate (from repo root), then fail on drift:

    uv run --frozen --package onolys-api python onolys/api/tools/gen_contracts.py
    uv run --frozen --package onolys-api python onolys/api/tools/gen_contracts.py --check
    git diff --exit-code -- onolys/api/openapi.json docs/contracts/public

The default writes OpenAPI and generated schemas in their feature folders under `docs/contracts/public/`. `--check` checks both without writing. `--out PATH` writes only OpenAPI elsewhere; `--out -` prints only OpenAPI to stdout. Add `--contracts-dir DIR` to also emit the grouped schemas to another directory. Generation needs no emulator or cloud credentials and makes no RPC. Output is deterministic (sorted keys, trailing newline). [Public contracts](../../docs/contracts/README.md)

## Audio upload and `validate`
`POST /v1/sessions/{id}/audio` (signed PUT to `uploads/{uid}/{sid}/{upload_id}`, canonical type in `required_headers`), `POST …/audio/complete` (requires a final change goal, then answers 202 and queues `validate`), `GET …/audio` (signed read of the original). The `validate` worker step (`audio/validate.py`) checks size, magic bytes and ffprobe (audio stream, no video, 1 s to the STT provider's `max_audio_s`, 20 min for Chirp 3), moves the object to `{uid}/{sid}/audio/original.{ext}`, transcodes to `canonical.flac` (16 kHz mono) and writes the `recordings/original` doc. It needs `ffmpeg`/`ffprobe` on PATH (in the image; CI `api` job installs them; the real-ffmpeg test is skipped when they are missing). Failure codes: `unsupported_audio` (bad magic bytes, video track), `audio_too_large`, `audio_too_long` (over `max_audio_s` of the session's STT provider entry in [`stt_providers.yaml`](../infra/stt_providers.yaml), 1200 s), `audio_unreadable` (ffprobe/ffmpeg failure, no audio stream, under 1 s, object missing); each deletes every object of the session's audio. Over-300 MB and unreadable files fail before any transcode. Validation checks the full recording before applying a coded span. The [MITI coded-portion limit](../../docs/mission.md#what-it-does) is 25 minutes. `canonical_audio_ref()` (`transcription/transcribe.py`) builds the `AudioRef` STT receives.

### Measure peak memory during audio validation

On Linux, keep the Firestore emulator running on port 8080. You can start it with the [local launcher](#local-run-and-image). With ffprobe and ffmpeg installed, run this from the repository root in a separate shell.

```sh
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 \
  uv run --package onolys-api python onolys/api/tools/measure_validate_memory.py --minutes 19
```

Pass `--minutes` explicitly for a sample between one second and 20 minutes. The tool generates a stereo 44.1 kHz WAV, runs validation with ffprobe and ffmpeg against a local blob store, and prints elapsed time, file sizes and peak resident memory for Python and the largest child process. [Benchmark tool](tools/measure_validate_memory.py) · [Validation limits](src/onolys_api/audio/validate.py)

## Rating card
`PUT/GET /v1/sessions/{id}/rating` (`routes/rating.py`) stores cards in Firestore. With `final=false`, the API validates and overwrites the draft. With `final=true`, it requires a nonblank `change_goal`, writes a `ratings/{rating_id}` revision, copies the goal to the session, and sets `rating_submitted` and `has_rating`. Both paths validate fields against the card schema built from `Engine.protocol()` and enforce the total card size limit.

## Evaluation

The worker passes the run's requested count to the engine and requires a report schema
version and run metadata before publishing. Missing output fields fail the run with
`output_invalid`.

## Background tasks

The product task table in `tasks/handlers.py` defines each kind's delivery name,
failure stage, and claim policy. Cloud Tasks and the local queue use the same
names, including the poll or recovery key
for transcription. The provider poll interval is 15 seconds. Once transcription
saves its result, it queues `detect-clinician` immediately. That task reserves
and queues the scoring run after recording the clinician assignment. The worker
uses the table’s failure stage to classify errors.
The delivery runner owns step and run leases and checks the current claim before
applying a run update. [Task runner](src/onolys_api/tasks/runner.py)

## Local run and image
Install Java 21, uv, curl and ffmpeg/ffprobe. From the repository root, install the Firebase CLI with `npm install --global "firebase-tools@$(cat .github/firebase-tools-version)"`. [Firebase CLI pin](../../.github/firebase-tools-version)

Run `onolys/api/scripts/dev.sh` from the repository root to start combined mode with local Firestore and Auth emulators and stub providers. The API serves on `$PORT`, which defaults to 8000. The local blob store
serves signed uploads and reads at `/v1/_fake_blob/{key}`. [Local blob route](src/onolys_api/routes/local_blob.py)

`FIREBASE_CONFIG` selects the emulator config, which defaults to `onolys/firebase/firebase.json`. Firestore and Auth use ports 8080 and 9099. The script starts both emulators if needed, sets `FIRESTORE_EMULATOR_HOST`, `FIREBASE_AUTH_EMULATOR_HOST` and `AUTH_PROJECT=demo-onolys`, and stops emulators it started on exit. Set `GCP_PROJECT` to override the local demo project. Web uses `VITE_API_BASE_URL=http://127.0.0.1:8000/v1` and Auth emulator `http://127.0.0.1:9099`.

Build the image from the repository root:

```sh
docker build -f onolys/api/Dockerfile --build-arg GIT_SHA=$(git rev-parse HEAD) -t onolys-api .
```

Use the local launcher above to run the service with the routes configuration and emulators. The image entrypoint accepts `SERVICE_MODE=api|worker|combined|voice` and serves on `$PORT` (Cloud Run injects it). The image contains ffmpeg and runs as non-root. The Redoc page and OpenAPI route are available when running the local or test service from the source checkout. The image and wheel exclude the documentation assets. [Dockerfile](Dockerfile) · [Entrypoint](docker-entrypoint.sh)

From the repo root, install the API workspace and run the same bounded selections as CI:

```sh
uv sync --frozen --package onolys-api
uv run --no-sync --package onolys-api pytest onolys/api \
  -m "not live and not firestore" -n 2 --durations=25
firebase emulators:exec --config onolys/firebase/firebase.json --only firestore,auth --project demo-onolys \
  'uv run --no-sync --package onolys-api pytest onolys/api -m "firestore and not live" -n 2 --dist worksteal --durations=25'
```

The first selection needs no emulator. The second starts both official emulators and runs two workers. Tests use isolated Firestore project IDs and unique Auth accounts. Both selections exclude `live` provider calls. Run `onolys/api/scripts/dev.sh --check` to check the local tools and port availability.

Lint the API, tests and reusable-module boundaries from the repo root:

```sh
uv run --no-sync --package onolys-api ruff check onolys/api
(cd onolys/api && uv run --no-sync --package onolys-api lint-imports pyproject.toml)
```

Import-linter enforces the engine public surface and keeps persistence, authentication,
tasks and transcription independent of app wiring, the session lifecycle and the
pipeline. Task and transcription workers can use session documents and models.
Ruff bans ownerless Firestore imports and accesses, with exceptions for the
explicit sweep query and the Firestore contract tests.
