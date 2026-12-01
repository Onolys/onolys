#!/usr/bin/env bash
# Run the API locally in combined mode with local Firestore and Auth emulators.
# Local blobs, in-process queue and stub providers need no cloud credentials.
# Usage: onolys/api/scripts/dev.sh [--check] [--quickstart]
#   (none)        serve on $PORT (default 8000) until Ctrl-C
#   --quickstart  start, run the quickstart curl script from the OpenAPI description, stop
#   --check       preflight only (tools and free port), then exit
# Sign in through the Auth emulator to obtain a bearer token.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
PORT="${PORT:-8000}"
FIREBASE_CONFIG="${FIREBASE_CONFIG:-$ROOT/onolys/firebase/firebase.json}"
MODE=serve

for arg in "$@"; do
  case "$arg" in
    --check) MODE=check ;;
    --quickstart) MODE=quickstart ;;
    -h|--help) sed -n '2,8p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "unknown flag: $arg (use --check, --quickstart)" >&2; exit 2 ;;
  esac
done

need=(uv curl java firebase)
[ "$MODE" = quickstart ] && need+=(jq ffmpeg)
failed=0
if [ ! -f "$FIREBASE_CONFIG" ]; then
  echo "preflight: Firebase config not found: $FIREBASE_CONFIG" >&2
  failed=1
fi
for tool in "${need[@]}"; do
  command -v "$tool" >/dev/null 2>&1 || { echo "preflight: '$tool' not found on PATH" >&2; failed=1; }
done
if command -v ss >/dev/null 2>&1 && [ -n "$(ss -ltnH "sport = :$PORT" 2>/dev/null)" ]; then
  echo "preflight: port $PORT is in use (set PORT=<free port>)" >&2
  failed=1
fi
[ "$failed" = 0 ] || exit 1
[ "$MODE" = check ] && { echo "preflight ok (port $PORT)"; exit 0; }

WORK="$(mktemp -d)"
SERVER_PID=""
EMULATOR_PID=""
cleanup() {
  [ -n "$SERVER_PID" ] && kill "$SERVER_PID" 2>/dev/null && wait "$SERVER_PID" 2>/dev/null || true
  [ -n "$EMULATOR_PID" ] && kill "$EMULATOR_PID" 2>/dev/null && wait "$EMULATOR_PID" 2>/dev/null || true
  rm -rf "$WORK"
}
trap cleanup EXIT INT TERM

export ENV=local SERVICE_MODE=combined ADAPTERS=stub GIT_SHA="${GIT_SHA:-dev}"
export ROUTES_FILE="${ROUTES_FILE:-$ROOT/onolys/infra/staging/routes.yaml}"
export APP_BASE_URL="${APP_BASE_URL:-http://localhost:5173}"
export CORS_ORIGINS="${CORS_ORIGINS-$APP_BASE_URL}"
export VOICE_URL="${VOICE_URL:-ws://127.0.0.1:$PORT}"
export FAKE_BLOB_DIR="$WORK/blobs" FAKE_BLOB_BASE_URL="http://127.0.0.1:$PORT"
export GCP_PROJECT="${GCP_PROJECT:-demo-onolys}"
export AUTH_PROJECT="$GCP_PROJECT"
export FIRESTORE_EMULATOR_HOST="${FIRESTORE_EMULATOR_HOST:-127.0.0.1:8080}"
export FIREBASE_AUTH_EMULATOR_HOST="${FIREBASE_AUTH_EMULATOR_HOST:-127.0.0.1:9099}"
if ! curl -sf "http://$FIREBASE_AUTH_EMULATOR_HOST/" >/dev/null || ! curl -sf "http://$FIRESTORE_EMULATOR_HOST/" >/dev/null; then
  firebase emulators:start --config "$FIREBASE_CONFIG" --only firestore,auth --project "$GCP_PROJECT" >"$WORK/emulators.log" 2>&1 &
  EMULATOR_PID=$!
  for _ in $(seq 1 100); do
    curl -sf "http://$FIREBASE_AUTH_EMULATOR_HOST/" >/dev/null && curl -sf "http://$FIRESTORE_EMULATOR_HOST/" >/dev/null && break
    kill -0 "$EMULATOR_PID" 2>/dev/null || { cat "$WORK/emulators.log" >&2; exit 1; }
    sleep 0.3
  done
  curl -sf "http://$FIREBASE_AUTH_EMULATOR_HOST/" >/dev/null && curl -sf "http://$FIRESTORE_EMULATOR_HOST/" >/dev/null || { cat "$WORK/emulators.log" >&2; exit 1; }
fi

cd "$ROOT"
UVICORN=(uv run --package onolys-api uvicorn --factory onolys_api.app:create_app
  --host 127.0.0.1 --port "$PORT")

if [ "$MODE" = serve ]; then
  echo "onolys-api combined mode on http://127.0.0.1:$PORT/v1 (docs: /v1/docs)"
  echo "Auth emulator: http://$FIREBASE_AUTH_EMULATOR_HOST"
  "${UVICORN[@]}"
  exit 0
fi

"${UVICORN[@]}" >"$WORK/server.log" 2>&1 &
SERVER_PID=$!
for _ in $(seq 1 100); do
  curl -sf "http://127.0.0.1:$PORT/v1/healthz" >/dev/null 2>&1 && break
  kill -0 "$SERVER_PID" 2>/dev/null || { cat "$WORK/server.log" >&2; echo "server exited" >&2; exit 1; }
  sleep 0.3
done
curl -sf "http://127.0.0.1:$PORT/v1/healthz" >/dev/null || { cat "$WORK/server.log" >&2; exit 1; }

ffmpeg -nostdin -v error -f lavfi -i "sine=frequency=440:duration=2" -c:a aac "$WORK/session.m4a"
curl -sf "http://127.0.0.1:$PORT/v1/openapi.json" | jq -r .info.description \
  | awk '/^```bash$/{f=1;next} /^```$/{f=0} f' >"$WORK/quickstart.sh"
[ -s "$WORK/quickstart.sh" ] || { echo "no quickstart in the OpenAPI description" >&2; exit 1; }

TOKEN="$(uv run --package onolys-api python - <<'PYTOKEN'
import os
import firebase_admin
import requests
from firebase_admin import auth
app = firebase_admin.initialize_app(options={"projectId": os.environ["AUTH_PROJECT"]})
email = "quickstart@example.org"
try:
    auth.create_user(email=email, password="local-password", email_verified=True, app=app)
except auth.EmailAlreadyExistsError:
    pass
response = requests.post(
    "http://" + os.environ["FIREBASE_AUTH_EMULATOR_HOST"] + "/identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=demo-key",
    json={"email": email, "password": "local-password", "returnSecureToken": True}, timeout=5,
)
response.raise_for_status()
print(response.json()["idToken"])
PYTOKEN
)"
BASE="http://127.0.0.1:$PORT/v1" AUTH="Authorization: Bearer $TOKEN" AUDIO="$WORK/session.m4a" \
  bash "$WORK/quickstart.sh"
